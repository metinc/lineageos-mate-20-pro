// SPDX-License-Identifier: GPL-2.0-only
/* V4L2 capture queue for the calibrated LYA preview streams. */

struct lya_camera_buffer {
	struct vb2_v4l2_buffer vb;
	struct list_head queued;
};

static const struct {
	const char *name;
	enum hisp200_trial_mode mode;
} lya_rear_camera_inputs[] = {
	{ "IMX600 main", HISP200_TRIAL_PREVIEW },
	{ "IMX350 ultrawide", HISP200_TRIAL_WIDE_PREVIEW },
	{ "OV08A10 telephoto", HISP200_TRIAL_TELE_PREVIEW },
};

struct lya_camera_capture {
	struct lya_dss_power *power;
	struct v4l2_device v4l2;
	struct video_device video;
	struct vb2_queue queue;
	struct mutex mutex;
	spinlock_t queued_lock;
	struct list_head queued;
	wait_queue_head_t ready;
	struct task_struct *worker;
	unsigned int sequence, input;
	unsigned int width, height, bytes, fps;
	bool front;
};

static bool lya_camera_has_buffer(struct lya_camera_capture *capture)
{
	bool present;

	spin_lock(&capture->queued_lock);
	present = !list_empty(&capture->queued);
	spin_unlock(&capture->queued_lock);
	return present;
}

static void lya_camera_uyvy_to_nv21(u8 *dst, const u8 *src, u32 width, u32 height, u32 stride)
{
	u8 *chroma = dst + width * height;
	u32 x, y;

	for (y = 0; y < height; y += 2) {
		const u8 *upper = src + y * stride * 2;
		const u8 *lower = upper + stride * 2;
		u8 *luma = dst + y * width;

		for (x = 0; x < width; x += 2, upper += 4, lower += 4) {
			luma[x] = upper[1];
			luma[x + 1] = upper[3];
			luma[width + x] = lower[1];
			luma[width + x + 1] = lower[3];
			chroma[x] = (upper[2] + lower[2] + 1) / 2;
			chroma[x + 1] = (upper[0] + lower[0] + 1) / 2;
		}
		chroma += width;
	}
}

static int lya_camera_consumed_frame(struct lya_camera_capture *capture,
				     const u8 *source, u32 stride, u64 timestamp)
{
	struct lya_camera_buffer *buffer;
	unsigned int line;
	u8 *destination;
	int ret;

	ret = wait_event_interruptible(capture->ready,
			kthread_should_stop() || lya_camera_has_buffer(capture));
	if (ret)
		return ret;
	if (kthread_should_stop())
		return -ECANCELED;

	spin_lock(&capture->queued_lock);
	buffer = list_first_entry(&capture->queued, struct lya_camera_buffer, queued);
	list_del_init(&buffer->queued);
	spin_unlock(&capture->queued_lock);
	destination = vb2_plane_vaddr(&buffer->vb.vb2_buf, 0);
	if (!capture->front && lya_rear_camera_inputs[capture->input].mode ==
	    HISP200_TRIAL_WIDE_PREVIEW) {
		lya_camera_uyvy_to_nv21(destination, source, capture->width, capture->height, stride);
	} else {
		for (line = 0; line < capture->height * 3 / 2; line++)
			memcpy(destination + line * capture->width,
			       source + line * stride, capture->width);
	}

	vb2_set_plane_payload(&buffer->vb.vb2_buf, 0, capture->bytes);
	buffer->vb.vb2_buf.timestamp = timestamp;
	buffer->vb.sequence = capture->sequence++;
	buffer->vb.field = V4L2_FIELD_NONE;
	vb2_buffer_done(&buffer->vb.vb2_buf, VB2_BUF_STATE_DONE);
	return 0;
}

static int lya_camera_queue_setup(struct vb2_queue *queue, unsigned int *count,
				  unsigned int *planes, unsigned int sizes[],
				  struct device *devices[])
{
	struct lya_camera_capture *capture = vb2_get_drv_priv(queue);

	if (*planes)
		return *planes == 1 && sizes[0] >= capture->bytes ? 0 : -EINVAL;
	*planes = 1;
	sizes[0] = capture->bytes;
	return 0;
}

static void lya_camera_queue_buffer(struct vb2_buffer *vb)
{
	struct lya_camera_capture *capture = vb2_get_drv_priv(vb->vb2_queue);
	struct lya_camera_buffer *buffer = container_of(to_vb2_v4l2_buffer(vb),
							struct lya_camera_buffer, vb);

	spin_lock(&capture->queued_lock);
	list_add_tail(&buffer->queued, &capture->queued);
	spin_unlock(&capture->queued_lock);
	wake_up_interruptible(&capture->ready);
}

static void lya_camera_return_buffers(struct lya_camera_capture *capture, enum vb2_buffer_state state)
{
	struct lya_camera_buffer *buffer, *next;
	LIST_HEAD(queued);

	spin_lock(&capture->queued_lock);
	list_splice_init(&capture->queued, &queued);
	spin_unlock(&capture->queued_lock);
	list_for_each_entry_safe(buffer, next, &queued, queued) {
		list_del_init(&buffer->queued);
		vb2_buffer_done(&buffer->vb.vb2_buf, state);
	}
}

static int lya_camera_worker(void *data)
{
	struct lya_camera_capture *capture = data;
	enum hisp200_trial_mode mode = capture->front ? HISP200_TRIAL_FRONT_PREVIEW :
					lya_rear_camera_inputs[capture->input].mode;
	int ret;

	ret = lya_camera_stream(capture->power, capture, mode);
	if (ret && ret != -ECANCELED) {
		dev_warn(capture->power->dev, "%s camera stream failed: %d\n",
			 capture->front ? "front" : "rear", ret);
		vb2_queue_error(&capture->queue);
	}
	return 0;
}

static int lya_camera_start_streaming(struct vb2_queue *queue, unsigned int count)
{
	struct lya_camera_capture *capture = vb2_get_drv_priv(queue);
	struct task_struct *worker;

	capture->sequence = 0;
	worker = kthread_create(lya_camera_worker, capture, "%s", capture->video.name);
	if (IS_ERR(worker)) {
		lya_camera_return_buffers(capture, VB2_BUF_STATE_QUEUED);
		return PTR_ERR(worker);
	}
	get_task_struct(worker);
	capture->worker = worker;
	wake_up_process(worker);
	return 0;
}

static void lya_camera_stop_streaming(struct vb2_queue *queue)
{
	struct lya_camera_capture *capture = vb2_get_drv_priv(queue);

	kthread_stop(capture->worker);
	put_task_struct(capture->worker);
	capture->worker = NULL;
	lya_camera_return_buffers(capture, VB2_BUF_STATE_ERROR);
}

static const struct vb2_ops lya_camera_queue_ops = {
	.queue_setup = lya_camera_queue_setup,
	.buf_queue = lya_camera_queue_buffer,
	.start_streaming = lya_camera_start_streaming,
	.stop_streaming = lya_camera_stop_streaming,
	.wait_prepare = vb2_ops_wait_prepare,
	.wait_finish = vb2_ops_wait_finish,
};

static int lya_camera_querycap(struct file *file, void *priv, struct v4l2_capability *cap)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	strscpy(cap->driver, "lya-hisp200", sizeof(cap->driver));
	strscpy(cap->card, capture->front ? "LYA IMX576 front" : "LYA IMX600 rear",
		sizeof(cap->card));
	strscpy(cap->bus_info, "platform:lya-hisp200", sizeof(cap->bus_info));
	return 0;
}

static int lya_camera_enum_format(struct file *file, void *priv, struct v4l2_fmtdesc *format)
{
	if (format->index)
		return -EINVAL;
	format->pixelformat = V4L2_PIX_FMT_NV21;
	return 0;
}

static int lya_camera_enum_sizes(struct file *file, void *priv, struct v4l2_frmsizeenum *size)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	if (size->index || size->pixel_format != V4L2_PIX_FMT_NV21)
		return -EINVAL;
	size->type = V4L2_FRMSIZE_TYPE_DISCRETE;
	size->discrete.width = capture->width;
	size->discrete.height = capture->height;
	return 0;
}

static int lya_camera_enum_intervals(struct file *file, void *priv, struct v4l2_frmivalenum *interval)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	if (interval->index || interval->pixel_format != V4L2_PIX_FMT_NV21 ||
	    interval->width != capture->width || interval->height != capture->height)
		return -EINVAL;
	interval->type = V4L2_FRMIVAL_TYPE_DISCRETE;
	interval->discrete = (struct v4l2_fract) { .numerator = 1, .denominator = capture->fps };
	return 0;
}

static int lya_camera_get_format(struct file *file, void *priv, struct v4l2_format *format)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	format->fmt.pix = (struct v4l2_pix_format) {
		.width = capture->width,
		.height = capture->height,
		.pixelformat = V4L2_PIX_FMT_NV21,
		.field = V4L2_FIELD_NONE,
		.bytesperline = capture->width,
		.sizeimage = capture->bytes,
		.colorspace = V4L2_COLORSPACE_REC709,
	};
	return 0;
}

static int lya_camera_set_format(struct file *file, void *priv, struct v4l2_format *format)
{
	if (vb2_is_busy(video_devdata(file)->queue))
		return -EBUSY;
	return lya_camera_get_format(file, priv, format);
}

static int lya_camera_stream_parameters(struct file *file, void *priv,
					struct v4l2_streamparm *parameters)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	if (parameters->type != V4L2_BUF_TYPE_VIDEO_CAPTURE)
		return -EINVAL;
	parameters->parm.capture = (struct v4l2_captureparm) {
		.capability = V4L2_CAP_TIMEPERFRAME,
		.timeperframe = { .numerator = 1, .denominator = capture->fps },
	};
	return 0;
}

static int lya_camera_enum_input(struct file *file, void *priv, struct v4l2_input *input)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	if (input->index >= (capture->front ? 1 : ARRAY_SIZE(lya_rear_camera_inputs)))
		return -EINVAL;
	input->type = V4L2_INPUT_TYPE_CAMERA;
	strscpy(input->name, capture->front ? "IMX576 front" : lya_rear_camera_inputs[input->index].name,
		sizeof(input->name));
	return 0;
}

static int lya_camera_get_input(struct file *file, void *priv, unsigned int *input)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	*input = capture->input;
	return 0;
}

static int lya_camera_set_input(struct file *file, void *priv, unsigned int input)
{
	struct lya_camera_capture *capture = video_drvdata(file);

	if (input >= (capture->front ? 1 : ARRAY_SIZE(lya_rear_camera_inputs)))
		return -EINVAL;
	if (vb2_is_busy(&capture->queue))
		return -EBUSY;
	capture->input = input;
	return 0;
}

static const struct v4l2_ioctl_ops lya_camera_ioctl_ops = {
	.vidioc_querycap = lya_camera_querycap,
	.vidioc_enum_input = lya_camera_enum_input,
	.vidioc_g_input = lya_camera_get_input,
	.vidioc_s_input = lya_camera_set_input,
	.vidioc_enum_fmt_vid_cap = lya_camera_enum_format,
	.vidioc_enum_framesizes = lya_camera_enum_sizes,
	.vidioc_enum_frameintervals = lya_camera_enum_intervals,
	.vidioc_g_fmt_vid_cap = lya_camera_get_format,
	.vidioc_s_fmt_vid_cap = lya_camera_set_format,
	.vidioc_try_fmt_vid_cap = lya_camera_get_format,
	.vidioc_g_parm = lya_camera_stream_parameters,
	.vidioc_s_parm = lya_camera_stream_parameters,
	.vidioc_reqbufs = vb2_ioctl_reqbufs,
	.vidioc_querybuf = vb2_ioctl_querybuf,
	.vidioc_qbuf = vb2_ioctl_qbuf,
	.vidioc_dqbuf = vb2_ioctl_dqbuf,
	.vidioc_streamon = vb2_ioctl_streamon,
	.vidioc_streamoff = vb2_ioctl_streamoff,
};

static const struct v4l2_file_operations lya_camera_fops = {
	.owner = THIS_MODULE,
	.open = v4l2_fh_open,
	.release = vb2_fop_release,
	.poll = vb2_fop_poll,
	.mmap = vb2_fop_mmap,
	.unlocked_ioctl = video_ioctl2,
};

static int lya_camera_register(struct lya_dss_power *power, bool front)
{
	struct lya_camera_capture *capture;
	struct vb2_queue *queue;
	int ret;

	capture = devm_kzalloc(power->dev, sizeof(*capture), GFP_KERNEL);
	if (!capture)
		return -ENOMEM;
	capture->power = power;
	capture->front = front;
	capture->width = front ? HISP200_FRONT_PREVIEW_WIDTH : HISP200_PREVIEW_WIDTH;
	capture->height = front ? HISP200_FRONT_PREVIEW_HEIGHT : HISP200_PREVIEW_HEIGHT;
	capture->bytes = capture->width * capture->height * 3 / 2;
	capture->fps = front ? 24 : 30;
	mutex_init(&capture->mutex);
	spin_lock_init(&capture->queued_lock);
	INIT_LIST_HEAD(&capture->queued);
	init_waitqueue_head(&capture->ready);
	ret = v4l2_device_register(power->dev, &capture->v4l2);
	if (ret)
		return ret;

	queue = &capture->queue;
	queue->type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	queue->io_modes = VB2_MMAP;
	queue->drv_priv = capture;
	queue->buf_struct_size = sizeof(struct lya_camera_buffer);
	queue->ops = &lya_camera_queue_ops;
	queue->mem_ops = &vb2_vmalloc_memops;
	queue->timestamp_flags = V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC;
	queue->lock = &capture->mutex;
	queue->min_queued_buffers = 1;
	queue->dev = power->dev;
	ret = vb2_queue_init(queue);
	if (ret)
		goto unregister_v4l2;

	strscpy(capture->video.name, front ? "lya-hisp200-front" : "lya-hisp200",
		sizeof(capture->video.name));
	capture->video.v4l2_dev = &capture->v4l2;
	capture->video.fops = &lya_camera_fops;
	capture->video.ioctl_ops = &lya_camera_ioctl_ops;
	capture->video.release = video_device_release_empty;
	capture->video.lock = &capture->mutex;
	capture->video.queue = queue;
	capture->video.device_caps = V4L2_CAP_VIDEO_CAPTURE | V4L2_CAP_STREAMING;
	video_set_drvdata(&capture->video, capture);
	ret = video_register_device(&capture->video, VFL_TYPE_VIDEO, -1);
	if (!ret)
		return 0;

	vb2_queue_release(queue);
unregister_v4l2:
	v4l2_device_unregister(&capture->v4l2);
	return ret;
}
