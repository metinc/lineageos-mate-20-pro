import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.opengl.EGL14;
import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLExt;
import android.opengl.EGLSurface;
import android.opengl.GLES20;
import android.view.Surface;

/** Exercises the public GLES-to-MediaCodec API without launching an activity. */
public final class AckAvcSurfaceProbe {
    private static final String MIME = MediaFormat.MIMETYPE_VIDEO_AVC;
    private static final int FRAME_RATE = 30;
    private static final int FRAME_COUNT = 12;

    private static void require(boolean condition, String operation) {
        if (!condition) {
            throw new IllegalStateException(operation);
        }
    }

    private static void drawToEncoder(MediaCodec codec, Surface input) {
        EGLDisplay display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY);
        int[] version = new int[2];
        require(EGL14.eglInitialize(display, version, 0, version, 1), "eglInitialize");
        EGLContext context = EGL14.EGL_NO_CONTEXT;
        EGLSurface window = EGL14.EGL_NO_SURFACE;
        try {
            int[] configAttributes = {
                EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT,
                EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT,
                EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8,
                EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
                EGLExt.EGL_RECORDABLE_ANDROID, 1, EGL14.EGL_NONE
            };
            EGLConfig[] configs = new EGLConfig[1];
            int[] count = new int[1];
            require(EGL14.eglChooseConfig(display, configAttributes, 0,
                    configs, 0, configs.length, count, 0) && count[0] == 1, "eglChooseConfig");
            int[] contextAttributes = {EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE};
            context = EGL14.eglCreateContext(
                    display, configs[0], EGL14.EGL_NO_CONTEXT, contextAttributes, 0);
            require(context != EGL14.EGL_NO_CONTEXT, "eglCreateContext");
            window = EGL14.eglCreateWindowSurface(
                    display, configs[0], input, new int[] {EGL14.EGL_NONE}, 0);
            require(window != EGL14.EGL_NO_SURFACE, "eglCreateWindowSurface");
            require(EGL14.eglMakeCurrent(display, window, window, context), "eglMakeCurrent");
            System.out.println("Renderer " + GLES20.glGetString(GLES20.GL_RENDERER));
            int frames = 0;
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            for (int i = 0; i < FRAME_COUNT; i++) {
                GLES20.glClearColor((float) i / FRAME_COUNT, 0.4f, 0.8f, 1.0f);
                GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
                require(EGLExt.eglPresentationTimeANDROID(
                        display, window, i * 1_000_000_000L / FRAME_RATE),
                        "eglPresentationTimeANDROID");
                require(EGL14.eglSwapBuffers(display, window),
                        "eglSwapBuffers at frame " + i + " error " + EGL14.eglGetError());
                for (int output; (output = codec.dequeueOutputBuffer(info, 0)) >= 0;) {
                    if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                        frames++;
                    }
                    codec.releaseOutputBuffer(output, false);
                }
            }
            codec.signalEndOfInputStream();
            long deadline = System.nanoTime() + 10_000_000_000L;
            while (System.nanoTime() < deadline) {
                int output = codec.dequeueOutputBuffer(info, 100_000);
                if (output < 0) {
                    continue;
                }
                boolean eos = (info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0;
                if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                    frames++;
                }
                codec.releaseOutputBuffer(output, false);
                if (eos) {
                    require(frames == FRAME_COUNT, "Encoded " + frames + " of " + FRAME_COUNT);
                    System.out.println("AVC_SURFACE_PASS frames=" + frames);
                    return;
                }
            }
            throw new IllegalStateException("Timed out waiting for AVC output EOS");
        } finally {
            EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE,
                    EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT);
            if (window != EGL14.EGL_NO_SURFACE) {
                EGL14.eglDestroySurface(display, window);
            }
            if (context != EGL14.EGL_NO_CONTEXT) {
                EGL14.eglDestroyContext(display, context);
            }
            EGL14.eglTerminate(display);
        }
    }

    public static void main(String[] args) throws Exception {
        int width = args.length >= 2 ? Integer.parseInt(args[0]) : 1280;
        int height = args.length >= 2 ? Integer.parseInt(args[1]) : 720;
        MediaFormat format = MediaFormat.createVideoFormat(MIME, width, height);
        format.setInteger(MediaFormat.KEY_COLOR_FORMAT,
                MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        format.setInteger(MediaFormat.KEY_BIT_RATE, 4_000_000);
        format.setInteger(MediaFormat.KEY_FRAME_RATE, FRAME_RATE);
        format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1);
        MediaCodec codec = args.length == 3 ? MediaCodec.createByCodecName(args[2])
                : MediaCodec.createEncoderByType(MIME);
        Surface input = null;
        try {
            System.out.println("Encoder " + codec.getName() + " at " + width + "x" + height);
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            input = codec.createInputSurface();
            require(input != null, "createInputSurface");
            codec.start();
            drawToEncoder(codec, input);
        } finally {
            if (input != null) {
                input.release();
            }
            codec.release();
        }
    }
}
