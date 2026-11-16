"""Portable section geometry of the returned SCI array; no host dependency."""
from astropy.io import fits
from astropy.wcs import WCS


def section_payload(bounds: tuple[int, int, int, int], header: fits.Header,
                    hdu_index: int, *, transformed: bool = False) -> dict:
    """Bounds are half-open x0,x1,y0,y1; WCS pixels are full output-array pixels."""
    encoded = None
    reason = ""
    try:
        wcs = WCS(header).celestial
        if not wcs.has_celestial:
            raise ValueError("No celestial WCS")
        if any(value is not None for value in (wcs.cpdis1, wcs.cpdis2, wcs.det2im1, wcs.det2im2)):
            raise ValueError("Lookup distortion requires an external table")
        if transformed and wcs.sip is not None:
            raise ValueError("Transformed SIP geometry is not supported")
        encoded = wcs.to_header(relax=True).tostring()
    except Exception as error:
        reason = str(error)
    return {"bounds_xy": list(bounds), "wcs_header": encoded,
            "source_hdu": hdu_index, "reason": reason}


def geometry_payload(shape: tuple[int, int], sections: tuple[dict, ...]) -> dict:
    return {"version": 1, "shape_yx": list(shape), "sections": list(sections),
            "accuracy": "header_unverified"}
