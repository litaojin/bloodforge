"""CPU Open Image Denoise for scene-linear Mitsuba color frames."""
import numpy as np


def denoise_hdr(radiance):
    """Denoise linear, potentially >1 RGB without changing the input."""
    color = np.ascontiguousarray(radiance, dtype=np.float32)
    if color.ndim != 3 or color.shape[2] != 3 or not all(color.shape[:2]):
        raise ValueError('denoising needs a nonempty H×W×3 RGB frame')
    if not np.isfinite(color).all():
        raise ValueError('cannot denoise non-finite radiance')
    try:
        import pyoidn as oidn
    except (ImportError, OSError) as exc:
        raise ValueError('OIDN CPU denoising is unavailable; run make denoise-setup') from exc
    output = np.empty_like(color)
    device = oidn.Device(oidn.OIDN_DEVICE_TYPE_CPU)
    try:
        device.commit()
        filter_ = oidn.Filter(device, oidn.OIDN_FILTER_TYPE_RT)
        try:
            filter_.set_image(oidn.OIDN_IMAGE_COLOR, color, oidn.OIDN_FORMAT_FLOAT3)
            filter_.set_image(oidn.OIDN_IMAGE_OUTPUT, output, oidn.OIDN_FORMAT_FLOAT3)
            filter_.set_bool('hdr', True)
            filter_.commit()
            filter_.execute()
            if error := device.get_error():
                raise RuntimeError(f'OIDN CPU denoising failed: {error}')
        finally:
            filter_.release()
    finally:
        device.release()
    if not np.isfinite(output).all():
        raise RuntimeError('OIDN produced non-finite radiance')
    return output
