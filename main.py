# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
import napari


from threei.ui.fits_loading.host import fits_host_t
from threei.ui.common.operation_manager import operation_manager_t
from threei.ui.filters.ls.highlight import mags_highlight_manager_t
from threei.ui.session.controller import session_controller_t

from threei.ui.center_dependency_recompute_manager import center_dependency_recompute_manager_t
from threei.app_metadata import app_window_title
from threei.ui.center_locator_controller import center_locator_controller_t
from threei.ui.display import display_manager_t
from threei.ui.layer_controls import contrast_control_panel_controller_t
from threei.ui.layer_bundle import layer_bundle_controller_t
from threei.ui.masks import image_mask_panel_controller_t
from threei.ui.processing import processing_manager_t
from threei.ui.observation.controller import observation_controller_t
from threei.ui.super_resolution import super_resolution_panel_controller_t
from threei.ui.super_resolution.reference_context import context_t as reference_context_t
from threei.ui.psf.controller import psf_panel_controller_t
from threei.ui.common.window_startup import create_viewer, show_viewer_maximized


def create_workspace ():
    viewer = create_viewer (app_window_title ())

    operation_manager_t.setup(viewer)
    fits_host_t.setup(viewer)
    mags_highlight_manager_t.setup (viewer)
    center_dependency_recompute_manager_t.setup (viewer)
    center_locator_controller_t.setup (viewer)
    processing_manager = processing_manager_t.setup (viewer)
    image_mask_panel_controller_t.setup (
        viewer,
        base_layer_resolver = processing_manager.base_layer_resolver
    )
    contrast_control_panel_controller_t.setup (viewer)
    display_manager_t.setup (viewer)
    reference_context = reference_context_t ()
    psf = psf_panel_controller_t.setup (
        viewer,
        roi_provider = reference_context.reference_roi,
        mask_registry = processing_manager.mask_registry
    )
    super_resolution_panel_controller_t.setup (
        viewer,
        psf_provider = psf,
        reference_context = reference_context,
        mask_registry = processing_manager.mask_registry
    )
    observation_controller_t.setup (viewer)
    layer_bundle_controller_t.setup (viewer)
    session_controller_t.setup (viewer)
    return viewer


def main ():
    viewer = create_workspace ()
    show_viewer_maximized (viewer)
    napari.run ()


if __name__ == "__main__":
    main ()
