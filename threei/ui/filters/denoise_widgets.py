"""Native Qt groups with portable magicgui value controls."""
from magicgui.widgets import Container, ComboBox, CheckBox, FloatSlider, FloatSpinBox, IntSlider, LineEdit
from qtpy.QtWidgets import QFormLayout, QTabWidget, QWidget, QLabel


class _form_t(Container):
    def __call__(self):
        self._pipeline_submit_current()


class denoise_panel_widgets_t:
    def __init__(self, on_change):
        self.on_change = on_change
        self.widget = _form_t(layout="vertical")
        self.controls = dict(
            method=ComboBox(name="method", choices=[("NLM", "nlm"), ("TV", "tv")], value="nlm"),
            additional_modes=CheckBox(name="additional_modes", value=False),
            noise_mode=ComboBox(name="noise_mode", choices=[("Estimate from source", "auto"), ("Background regions", "background"), ("Manual sigma", "manual")], value="auto"),
            noise_sigma=FloatSpinBox(name="noise_sigma", min=0, max=1e6, step=.01, value=0),
            background_regions=LineEdit(name="background_regions", value=""),
            nlm_h_factor=FloatSlider(name="nlm_h_factor", min=0, max=2, step=.05, value=.7),
            tv_weight_units=ComboBox(name="tv_weight_units", choices=[("Relative to noise sigma", "noise_sigma"), ("Absolute data units", "absolute")], value="noise_sigma"),
            tv_weight=FloatSpinBox(name="tv_weight", min=0, max=1e6, step=.01, value=.02),
            patch_size=IntSlider(name="patch_size", min=1, max=15, value=5),
            patch_distance=IntSlider(name="patch_distance", min=1, max=20, value=6),
            levels=IntSlider(name="levels", min=1, max=6, value=3),
            starlet_threshold=FloatSpinBox(name="starlet_threshold", min=0, max=20, step=.1, value=3),
            scale_factors=LineEdit(name="scale_factors", value="1,1,1,1,1,1"),
            bayes_strength=FloatSpinBox(name="bayes_strength", min=0, max=10, step=.1, value=1),
            show_diagnostics=CheckBox(name="show_diagnostics", value=False),
        )
        top = QFormLayout()
        self.widget.native.layout().addLayout(top)
        for name, label in (("method", "Method"), ("additional_modes", "Additional modes")):
            top.addRow(label, self.controls[name].native)
        tabs = QTabWidget()
        for title, fields in (
            ("noise", (("noise_mode", "Noise"), ("noise_sigma", "Sigma"), ("background_regions", "Background bounds"))),
            ("NLM / TV", (("nlm_h_factor", "NLM strength"), ("patch_size", "Patch size"), ("patch_distance", "Search radius"), ("tv_weight_units", "TV units"), ("tv_weight", "TV strength"))),
            ("wavelets", (("levels", "Levels"), ("starlet_threshold", "Starlet threshold (sigma)"), ("scale_factors", "Scale factors"), ("bayes_strength", "Bayes noise multiplier"))),
        ):
            page = QWidget()
            form = QFormLayout(page)
            for name, label in fields:
                form.addRow(label, self.controls[name].native)
            tabs.addTab(page, title)
        self.widget.native.layout().addWidget(tabs)
        bottom = QFormLayout()
        bottom.addRow("Diagnostic layers (full run)", self.controls["show_diagnostics"].native)
        self.widget.native.layout().addLayout(bottom)
        for name, control in self.controls.items():
            setattr(self.widget, name, control)
            control.changed.connect(self.widget.changed.emit)
        self.widget._pipeline_submit_current = self.submit_current
        self.widget._denoise_panel_widgets = self
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.widget.native.layout().addWidget(self.status)
        self.widget.changed.connect(self.submit_current)

    @classmethod
    def create(cls, on_change):
        return cls(on_change).widget

    def submit_current(self, *_args):
        try:
            self.on_change(**{name: control.value for name, control in self.controls.items()})
        except ValueError as exc:
            self.status.setText(str(exc))
        else:
            self.status.clear()
