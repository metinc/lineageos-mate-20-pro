"""Opt-in Android RGB formats for the retained LYA DRM display."""


def prepare(driver: bytes, core: bytes) -> tuple[bytes, bytes]:
    driver_text = driver.decode()
    anchor = 'static const u32 formats[] = { DRM_FORMAT_XRGB8888 };'
    assert driver_text.count(anchor) == 1
    driver_text = driver_text.replace(anchor, '''static const u32 formats[] = {
\tDRM_FORMAT_XRGB8888, DRM_FORMAT_ARGB8888,
\tDRM_FORMAT_XBGR8888, DRM_FORMAT_ABGR8888,
};''')
    text = core.decode()
    anchor = '} else if (fb_format == DRM_FORMAT_XRGB8888) {'
    assert text.count(anchor) == 1
    text = text.replace(anchor, '''} else if ((fb_format == DRM_FORMAT_XBGR8888 ||
\t\t    fb_format == DRM_FORMAT_ABGR8888) &&
\t\t   (dst_format == DRM_FORMAT_XRGB8888 ||
\t\t    dst_format == DRM_FORMAT_ARGB8888)) {
\t\t/* The red/blue exchange is symmetric. A primary RGB scanout
\t\t * is opaque; use the existing converter to fill alpha as well.
\t\t */
\t\tdrm_fb_xrgb8888_to_abgr8888(dst, dst_pitch, src, fb, clip, state);
\t\treturn 0;
\t} else if (fb_format == DRM_FORMAT_XRGB8888) {''')
    return driver_text.encode(), text.encode()
