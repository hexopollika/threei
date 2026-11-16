# Copyright (c) 2026 Sattarov T.N.
# Licensed under the MIT License
from __future__ import annotations

from dataclasses import dataclass

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from threei.processing import (
    default_sr_drizzle_backend_for_ui,
    numba_available,
    sr_drizzle_backend_choices,
    sr_output_dtype_choices,
    sr_output_mode_choices,
)
from threei.ui.super_resolution.recommendations import COUPLING_PROFILES
from threei.ui.super_resolution.runtime import (
    _DEFAULT_VAR_TO_ERR_FLOOR,
    _DEFAULT_VAR_TO_ERR_POLICY,
    _VAR_TO_ERR_POLICIES,
)


@dataclass
class super_resolution_panel_widgets_t:
    panel: QWidget
    reference_combo: QComboBox
    layer_list: QListWidget
    select_all_button: QPushButton
    clear_all_button: QPushButton
    output_mode_combo: QComboBox
    output_dtype_combo: QComboBox
    scale_spin: QSpinBox
    roi_spin: QSpinBox
    pixfrac_spin: QDoubleSpinBox
    ibp_iters_spin: QSpinBox
    ibp_step_spin: QDoubleSpinBox
    backend_combo: QComboBox
    backend_status_label: QLabel
    use_err_checkbox: QCheckBox
    var_to_err_policy_combo: QComboBox
    var_to_err_floor_spin: QDoubleSpinBox
    use_dq_checkbox: QCheckBox
    use_image_masks_checkbox: QCheckBox
    err_floor_spin: QDoubleSpinBox
    show_weight_checkbox: QCheckBox
    recommendation_label: QLabel
    run_button: QPushButton
    status: QLabel
    mode_combo: QComboBox
    unknown_band_edit: QLineEdit
    unknown_band_label: QLabel
    psf_detail: QLabel
    psf_iterations: QSpinBox
    psf_regularization: QDoubleSpinBox
    psf_spatial: QCheckBox
    psf_spatial_controls: QWidget
    psf_background_regularization: QDoubleSpinBox
    psf_protected_radius: QDoubleSpinBox
    psf_transition_width: QDoubleSpinBox
    psf_controls: QWidget
    psf_solver: QComboBox
    keep_result: QCheckBox
    compare_button: QPushButton
    multiband_controls: QWidget
    multiband_components: QSpinBox
    multiband_link: QDoubleSpinBox
    multiband_stationary: QCheckBox
    recommendation_mode: QComboBox
    coupling_profile: QComboBox


def create_sr_panel_widgets ():
    panel = QWidget ()
    root = QVBoxLayout (panel)

    title = QLabel ("Target MFSR (WCS)")
    title.setAlignment (Qt.AlignmentFlag.AlignLeft)
    root.addWidget (title)

    form = QFormLayout ()
    root.addLayout (form)

    backend_combo = QComboBox ()
    for label, value in sr_drizzle_backend_choices ():
        backend_combo.addItem (label, value)
    backend_index = backend_combo.findData (default_sr_drizzle_backend_for_ui ())
    if backend_index >= 0:
        backend_combo.setCurrentIndex (backend_index)
    form.addRow ("Backend", backend_combo)

    mode_combo = QComboBox()
    mode_combo.addItem("Classic", "classic")
    mode_combo.addItem("Single-band", "single_band")
    mode_combo.addItem("Single-band + PSF (experimental)", "single_band_psf")
    mode_combo.addItem("Multi-band + PSF (experimental)", "multi_band")
    mode_combo.setToolTip("Classic preserves the existing algorithm. Single-band requires one confirmed filter; Multi-band requires at least two and an assigned target PSF for every frame.")
    form.addRow("Mode", mode_combo)
    unknown_band_edit = QLineEdit()
    unknown_band_edit.setPlaceholderText("Telescope/instrument:filter")
    unknown_band_edit.setToolTip("Explicit identity for unknown filters only; copy a known identity to match it. Does not override known filters.")
    unknown_band_label = QLabel("Unknown band")
    form.addRow(unknown_band_label, unknown_band_edit)
    unknown_band_label.hide()
    unknown_band_edit.hide()

    backend_status_label = QLabel ("" if numba_available () else "Numba backend unavailable")
    backend_status_label.setWordWrap (True)
    if backend_status_label.text ():
        form.addRow ("", backend_status_label)

    reference_combo = QComboBox ()
    form.addRow ("Reference", reference_combo)

    layer_list = QListWidget ()
    layer_list.setAlternatingRowColors (True)
    layer_list.setMinimumHeight (140)
    layer_list.setStyleSheet (
        """
        QListWidget {
            background-color: #3f4654;
            border: 1px solid #4b5464;
            color: #e8edf6;
        }
        QListWidget::item {
            background-color: #3f4654;
            color: #e8edf6;
        }
        QListWidget::item:alternate {
            background-color: #464f5f;
        }
        QListWidget::item:selected {
            background-color: #5a6f93;
            color: #ffffff;
        }
        """
    )
    form.addRow ("Frames", layer_list)

    layer_buttons = QWidget ()
    layer_buttons_layout = QHBoxLayout (layer_buttons)
    layer_buttons_layout.setContentsMargins (0, 0, 0, 0)
    select_all_button = QPushButton ("Select all")
    clear_all_button = QPushButton ("Clear")
    layer_buttons_layout.addWidget (select_all_button)
    layer_buttons_layout.addWidget (clear_all_button)
    form.addRow ("", layer_buttons)

    psf_detail = QLabel()
    psf_detail.setTextFormat(Qt.TextFormat.PlainText)
    psf_detail.setWordWrap(True)
    form.addRow("PSF", psf_detail)
    psf_controls = QWidget()
    psf_form = QFormLayout(psf_controls)
    psf_form.setContentsMargins(0, 0, 0, 0)
    psf_solver = QComboBox()
    psf_solver.addItem('CG + PyAMG', 'amg')
    psf_solver.addItem('CG', 'cg')
    psf_solver.setToolTip('Same PSF model; PyAMG accelerates convergence. Missing PyAMG is reported without changing solver.')
    psf_form.addRow('Solver', psf_solver)
    psf_iterations = QSpinBox()
    psf_iterations.setRange(1, 10000)
    psf_iterations.setValue(500)
    psf_iterations.setToolTip('Maximum iterations; stops earlier at relative normal residual 1e-8. A limit is not proof of convergence.')
    psf_regularization = QDoubleSpinBox()
    psf_regularization.setDecimals(5)
    psf_regularization.setRange(0.00001, 10.)
    psf_regularization.setValue(0.01)
    psf_regularization.setSingleStep(0.005)
    psf_form.addRow("PSF iterations", psf_iterations)
    psf_form.addRow("Regularization / core λ", psf_regularization)
    psf_spatial = QCheckBox('Spatial regularization (experimental)')
    psf_spatial.setToolTip('Core λ is Regularization above. Uses one target-centred map across filters; Auto never enables it.')
    psf_form.addRow(psf_spatial)
    psf_spatial_controls = QWidget()
    spatial_form = QFormLayout(psf_spatial_controls)
    spatial_form.setContentsMargins(0, 0, 0, 0)
    psf_background_regularization = QDoubleSpinBox()
    psf_background_regularization.setDecimals(5)
    psf_background_regularization.setRange(.00001, 10.)
    psf_background_regularization.setValue(.03)
    psf_background_regularization.setToolTip('Must be at least the core λ. 0.03 is the cautious experimental starting value.')
    psf_background_regularization.setSingleStep(.005)
    psf_protected_radius = QDoubleSpinBox()
    psf_protected_radius.setRange(0., 100000.)
    psf_protected_radius.setValue(64.)
    psf_protected_radius.setSuffix(' native px')
    psf_transition_width = QDoubleSpinBox()
    psf_transition_width.setRange(.01, 100000.)
    psf_transition_width.setValue(32.)
    psf_transition_width.setSuffix(' native px')
    spatial_form.addRow('Background λ', psf_background_regularization)
    spatial_form.addRow('Protected radius', psf_protected_radius)
    spatial_form.addRow('Transition width', psf_transition_width)
    spatial_note = QLabel('Stronger background smoothing can suppress thin jets. Keep results, switch off and rerun for a uniform control. Compare saved results shows the λ map and boundaries.')
    spatial_note.setWordWrap(True)
    spatial_form.addRow(spatial_note)
    psf_spatial_controls.setEnabled(False)
    psf_form.addRow(psf_spatial_controls)
    keep_result = QCheckBox('Keep as a new comparison result')
    keep_result.setChecked(True)
    psf_form.addRow(keep_result)
    compare_button = QPushButton('Compare saved PSF reconstructions')
    psf_form.addRow(compare_button)
    psf_note = QLabel("Experimental effective PSF model. Requires comparable brightness within each filter. No automatic throughput calibration. Inspect residuals and sensitivity.")
    psf_note.setWordWrap(True)
    psf_form.addRow(psf_note)
    form.addRow(psf_controls)
    multiband_controls = QWidget()
    multiband_form = QFormLayout(multiband_controls)
    multiband_form.setContentsMargins(0, 0, 0, 0)
    multiband_components = QSpinBox()
    multiband_components.setRange(1, 2)
    multiband_form.addRow('Shared components', multiband_components)
    coupling_profile = QComboBox()
    for key, label, _ in COUPLING_PROFILES:
        coupling_profile.addItem(label, key)
    coupling_profile.addItem("Custom", "custom")
    coupling_profile.setCurrentIndex(coupling_profile.findData('weak'))
    coupling_profile.setToolTip("Experimental coupling levels; their effect depends on regularization and data. Selection changes only coupling. Compare residuals with independent controls.")
    multiband_form.addRow('Coupling profile', coupling_profile)
    multiband_link = QDoubleSpinBox()
    multiband_link.setDecimals(5)
    multiband_link.setRange(0., 10.)
    multiband_link.setSingleStep(0.005)
    multiband_link.setValue(0.003)
    multiband_form.addRow('Band coupling', multiband_link)
    multiband_stationary = QCheckBox('Assume unchanged scene across selected exposures')
    multiband_form.addRow(multiband_stationary)
    note = QLabel('Separate band images and independent controls on one grid. Counts are converted to rates with ERR weights; backgrounds are retained. Spectral weights include background and instrument throughput; they are not calibrated colours. Two components require at least three filters. Inspect weak-band residuals when changing coupling.')
    note.setWordWrap(True)
    multiband_form.addRow(note)
    form.addRow(multiband_controls)
    multiband_controls.hide()
    psf_controls.hide()

    output_mode_combo = QComboBox ()
    for label, value in sr_output_mode_choices ():
        output_mode_combo.addItem (label, value)
    form.addRow ("Output", output_mode_combo)

    output_dtype_combo = QComboBox ()
    for label, value in sr_output_dtype_choices ():
        output_dtype_combo.addItem (label, value)
    form.addRow ("Output dtype", output_dtype_combo)

    scale_spin = QSpinBox ()
    scale_spin.setRange (1, 8)
    scale_spin.setValue (2)
    form.addRow ("Scale", scale_spin)

    roi_spin = QSpinBox ()
    roi_spin.setRange (16, 4096)
    roi_spin.setSingleStep (16)
    roi_spin.setValue (256)
    form.addRow ("ROI radius", roi_spin)

    pixfrac_spin = QDoubleSpinBox ()
    pixfrac_spin.setRange (0.1, 1.0)
    pixfrac_spin.setDecimals (2)
    pixfrac_spin.setSingleStep (0.05)
    pixfrac_spin.setValue (0.8)
    form.addRow ("Pixfrac", pixfrac_spin)

    ibp_iters_spin = QSpinBox ()
    ibp_iters_spin.setRange (0, 25)
    ibp_iters_spin.setValue (0)
    form.addRow ("IBP iters", ibp_iters_spin)

    ibp_step_spin = QDoubleSpinBox ()
    ibp_step_spin.setRange (0.05, 2.0)
    ibp_step_spin.setDecimals (2)
    ibp_step_spin.setSingleStep (0.05)
    ibp_step_spin.setValue (1.0)
    form.addRow ("IBP step", ibp_step_spin)

    use_err_checkbox = QCheckBox ()
    use_err_checkbox.setChecked (True)
    form.addRow ("Use ERR", use_err_checkbox)

    var_to_err_policy_combo = QComboBox ()
    for policy in _VAR_TO_ERR_POLICIES:
        var_to_err_policy_combo.addItem (policy)
    var_to_err_policy_combo.setCurrentText (_DEFAULT_VAR_TO_ERR_POLICY)
    form.addRow ("VAR->ERR", var_to_err_policy_combo)

    var_to_err_floor_spin = QDoubleSpinBox ()
    var_to_err_floor_spin.setRange (1e-12, 1e-2)
    var_to_err_floor_spin.setDecimals (8)
    var_to_err_floor_spin.setSingleStep (1e-6)
    var_to_err_floor_spin.setValue (_DEFAULT_VAR_TO_ERR_FLOOR)
    form.addRow ("VAR floor", var_to_err_floor_spin)

    use_dq_checkbox = QCheckBox ()
    use_dq_checkbox.setChecked (True)
    form.addRow ("Use DQ", use_dq_checkbox)
    use_image_masks_checkbox = QCheckBox()
    use_image_masks_checkbox.setChecked(True)
    use_image_masks_checkbox.setToolTip("Exclude enabled masks in each source FITS coordinate system; combine with ERR/DQ weights.")
    form.addRow("Use image masks", use_image_masks_checkbox)

    err_floor_spin = QDoubleSpinBox ()
    err_floor_spin.setRange (1e-12, 1e-2)
    err_floor_spin.setDecimals (8)
    err_floor_spin.setSingleStep (1e-6)
    err_floor_spin.setValue (1e-6)
    form.addRow ("ERR floor", err_floor_spin)

    show_weight_checkbox = QCheckBox ()
    show_weight_checkbox.setChecked (False)
    form.addRow ("Show weight", show_weight_checkbox)

    recommendation_mode = QComboBox()
    recommendation_mode.addItem("Auto — starting profile", "auto")
    recommendation_mode.addItem("Manual", "manual")
    form.addRow("Settings", recommendation_mode)
    recommendation_label = QLabel ("Recommendations appear when at least 2 FITS frames are selected.")
    recommendation_label.setWordWrap (True)
    recommendation_label.setAlignment (Qt.AlignmentFlag.AlignLeft)
    root.addWidget (recommendation_label)

    run_button = QPushButton ("Run Target MFSR")
    root.addWidget (run_button)

    status = QLabel ("Select at least 2 FITS image layers and set target center for each.")
    status.setWordWrap (True)
    status.setAlignment (Qt.AlignmentFlag.AlignLeft)
    root.addWidget (status)

    return super_resolution_panel_widgets_t (
        panel,
        reference_combo,
        layer_list,
        select_all_button,
        clear_all_button,
        output_mode_combo,
        output_dtype_combo,
        scale_spin,
        roi_spin,
        pixfrac_spin,
        ibp_iters_spin,
        ibp_step_spin,
        backend_combo,
        backend_status_label,
        use_err_checkbox,
        var_to_err_policy_combo,
        var_to_err_floor_spin,
        use_dq_checkbox,
        use_image_masks_checkbox,
        err_floor_spin,
        show_weight_checkbox,
        recommendation_label,
        run_button,
        status,
        mode_combo,
        unknown_band_edit,
        unknown_band_label,
        psf_detail,
        psf_iterations,
        psf_regularization,
        psf_spatial,
        psf_spatial_controls,
        psf_background_regularization,
        psf_protected_radius,
        psf_transition_width,
        psf_controls,
        psf_solver,
        keep_result,
        compare_button,
        multiband_controls,
        multiband_components,
        multiband_link,
        multiband_stationary,
        recommendation_mode,
        coupling_profile,
    )
