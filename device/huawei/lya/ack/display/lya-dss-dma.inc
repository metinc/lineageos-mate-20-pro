/* SPDX-License-Identifier: GPL-2.0-only */
/* Candidate allocator for shared display/GPU DMA-BUFs. The display plane is
 * still the retained shadow-copy implementation; this is not direct scanout.
 * Only the explicit DT property selects this backend.
 */
/* The retained direct path is in physical bypass, so DMA contiguity alone
 * (possibly an IOVA) is insufficient. Walk the original physical entries
 * and the mapped DMA entries separately; both must cover the complete buffer
 * contiguously at the same address, within the controller's 32-bit range.
 * This does not establish the DSS SMMU stream configuration or cache/fences.
 */
static int lya_dma_validate_phys(struct sg_table *sgt, u64 size, u64 *physical)
{
	struct scatterlist *sg;
	u64 base = 0, covered = 0, start, len;
	unsigned int i;

	if (!sgt || !sgt->sgl || !sgt->orig_nents || !size || !physical)
		return -EINVAL;
	for_each_sg(sgt->sgl, sg, sgt->orig_nents, i) {
		if (!sg_page(sg) || !sg->length)
			return -EINVAL;
		start = sg_phys(sg);
		if (!covered) {
			base = start;
			if (base < 0x8000 || base >= (1ULL << 32) ||
			    size > (1ULL << 32) - base)
				return -ERANGE;
		}
		if (start != base + covered)
			return -EINVAL;
		len = min_t(u64, sg->length, size - covered);
		covered += len;
		if (covered == size)
			break;
	}
	if (covered != size)
		return -EINVAL;
	*physical = base;
	return 0;
}

static int lya_dma_validate_sgt(struct sg_table *sgt, u64 size)
{
	struct scatterlist *sg;
	u64 base, covered = 0, len;
	unsigned int i;
	int ret = lya_dma_validate_phys(sgt, size, &base);

	if (ret)
		return ret;
	if (!sgt->nents)
		return -EINVAL;
	covered = 0;
	for_each_sg(sgt->sgl, sg, sgt->nents, i) {
		if (!sg_dma_len(sg) || (u64)sg_dma_address(sg) != base + covered)
			return -EINVAL;
		len = min_t(u64, sg_dma_len(sg), size - covered);
		covered += len;
		if (covered == size)
			break;
	}
	return covered == size ? 0 : -EINVAL;
}

static int lya_dma_dumb_create(struct drm_file *file, struct drm_device *dev,
			       struct drm_mode_create_dumb *args)
{
	struct drm_gem_dma_object *dma_obj;
	struct sg_table *sgt;
	u64 pitch, size, physical;
	int ret;

	if (!args->width || !args->height || !args->bpp || args->bpp > 32 ||
	    (args->bpp & 7))
		return -EINVAL;
	pitch = (u64)args->width * (args->bpp / 8);
	pitch = ALIGN(pitch, 16);
	if (pitch > U32_MAX || check_mul_overflow(pitch, (u64)args->height, &size))
		return -EOVERFLOW;
	if (size > U32_MAX)
		return -ERANGE;
	dma_obj = drm_gem_dma_create(dev, size);
	if (IS_ERR(dma_obj))
		return PTR_ERR(dma_obj);
	sgt = drm_gem_dma_get_sg_table(dma_obj);
	if (IS_ERR(sgt)) {
		ret = PTR_ERR(sgt);
		goto put;
	}
	ret = lya_dma_validate_phys(sgt, dma_obj->base.size, &physical);
	sg_free_table(sgt);
	kfree(sgt);
	if (!ret && physical != (u64)dma_obj->dma_addr)
		ret = -EINVAL;
	if (!ret)
		ret = drm_gem_handle_create(file, &dma_obj->base, &args->handle);
	if (!ret) {
		args->pitch = pitch;
		args->size = size;
	}
put:
	drm_gem_object_put(&dma_obj->base);
	return ret;
}

static struct drm_gem_object *
lya_dma_prime_import_sg_table(struct drm_device *dev,
			      struct dma_buf_attachment *attach,
			      struct sg_table *sgt)
{
	int ret = lya_dma_validate_sgt(sgt, attach->dmabuf->size);

	if (ret)
		return ERR_PTR(ret);
	/* Direct scanout never dereferences the imported object's CPU mapping.
	 * Avoid rejecting exporters which cannot provide one. The shadow-copy
	 * path still needs vmap and must keep the existing helper. */
	if (to_lya(dev)->direct_dma_import)
		return drm_gem_dma_prime_import_sg_table(dev, attach, sgt);
	return drm_gem_dma_prime_import_sg_table_vmap(dev, attach, sgt);
}

static const struct drm_driver lya_cma_drm_driver = {
	.dumb_create = lya_dma_dumb_create,
	.gem_prime_import_sg_table = lya_dma_prime_import_sg_table,
	.name = "lya-boot-display",
	.desc = "LYA retained display with experimental contiguous DMA-BUFs",
	.major = 1,
	.minor = 0,
	.driver_features = DRIVER_ATOMIC | DRIVER_GEM | DRIVER_MODESET,
	.fops = &lya_drm_fops,
};

static int lya_dma_prepare(struct device *dev)
{
	if (!of_property_read_bool(dev->of_node, "huawei,experimental-cma-buffers"))
		return 0;
	/* A DMA IOVA is not necessarily a physical address. Do not choose this
	 * backend for a device already attached to an IOMMU domain.
	 */
	if (iommu_get_domain_for_dev(dev))
		return -EINVAL;
	return dma_set_mask_and_coherent(dev, DMA_BIT_MASK(32));
}

static const struct drm_driver *lya_choose_drm_driver(struct device *dev)
{
	return of_property_read_bool(dev->of_node, "huawei,experimental-cma-buffers") ?
		&lya_cma_drm_driver : &lya_drm_driver;
}

/* Atomic validation for the future physical direct path. The current plane
 * still uses the shadow helper, so this does not program any DMA address.
 * All GEM objects here originate from the checked CMA allocator/importer.
 */
#include "lya-boe-scanout.h"
static int lya_dma_validate_plane(struct drm_plane *plane,
				  struct drm_atomic_state *atomic_state)
{
	struct drm_plane_state *state;
	struct drm_framebuffer *fb;
	struct drm_gem_object *obj;
	struct drm_gem_dma_object *dma_obj;
	u64 bytes, offset, address;

	if (!of_property_read_bool(plane->dev->dev->of_node,
				   "huawei,experimental-cma-buffers"))
		return 0;
	state = drm_atomic_get_new_plane_state(atomic_state, plane);
	if (!state)
		return -EINVAL;
	if (!state->visible)
		return 0;
	fb = state->fb;
	if (!fb || !fb->format || fb->format->num_planes != 1 ||
	    fb->modifier != DRM_FORMAT_MOD_LINEAR ||
	    fb->width != LYA_SCAN_WIDTH || fb->height != LYA_SCAN_HEIGHT ||
	    state->src_x || state->src_y ||
	    state->src_w != (LYA_SCAN_WIDTH << 16) ||
	    state->src_h != (LYA_SCAN_HEIGHT << 16) ||
	    state->crtc_x || state->crtc_y || state->crtc_w != LYA_SCAN_WIDTH ||
	    state->crtc_h != LYA_SCAN_HEIGHT || state->rotation != DRM_MODE_ROTATE_0)
		return -EINVAL;
	switch (fb->format->format) {
	case DRM_FORMAT_XRGB8888: case DRM_FORMAT_ARGB8888:
	case DRM_FORMAT_XBGR8888: case DRM_FORMAT_ABGR8888:
		break;
	default:
		return -EINVAL;
	}
	if (fb->pitches[0] < LYA_SCAN_WIDTH * 4U ||
	    (fb->pitches[0] & 15) || fb->pitches[0] / 16U > 0xffffU)
		return -EINVAL;
	obj = drm_gem_fb_get_obj(fb, 0);
	if (!obj)
		return -EINVAL;
	dma_obj = to_drm_gem_dma_obj(obj);
	offset = fb->offsets[0];
	bytes = (u64)fb->pitches[0] * LYA_SCAN_HEIGHT;
	if (offset > obj->size || bytes > obj->size - offset ||
	    check_add_overflow((u64)dma_obj->dma_addr, offset, &address) ||
	    address < 0x8000 || (address & 15) || address >= (1ULL << 32) ||
	    bytes > (1ULL << 32) - address)
		return -ERANGE;
	return 0;
}
