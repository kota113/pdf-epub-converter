from __future__ import annotations

import io

from PIL import Image


def patch_drawable_canvas_streamlit_image_api() -> None:
    """Restore the Streamlit image_to_url API expected by streamlit-drawable-canvas."""
    import streamlit.elements.image as st_image
    from streamlit.runtime import get_instance

    if hasattr(st_image, "image_to_url"):
        return

    def image_to_url(
        image: Image.Image,
        width: int,
        clamp: bool,
        channels: str,
        output_format: str,
        image_id: str,
    ) -> str:
        del width, clamp
        converted = image.convert(channels)
        buffer = io.BytesIO()
        converted.save(buffer, format=output_format)
        return get_instance().media_file_mgr.add(
            buffer.getvalue(),
            f"image/{output_format.lower()}",
            image_id,
        )

    st_image.image_to_url = image_to_url
