"""Guided Prompter dialog for converting map requirements into a safe prompt."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QTextEdit, QVBoxLayout,
)


class MapPrompterDialog(QDialog):
    """Collect explicit user intent; never invents IDs or map details."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Prompter — Diseñador de mapas")
        self.setModal(False)
        self.setMinimumSize(620, 680)
        self.setWindowFlag(Qt.Window, True)
        self._fields: dict[str, QLineEdit] = {}

        root = QVBoxLayout(self)
        title = QLabel("PROMPTER DE MAPAS")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size:18px;font-weight:700;padding:10px;")
        root.addWidget(title)
        subtitle = QLabel("Describe tus requisitos; el procedural resolverá assets oficiales.")
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFormAlignment(Qt.AlignCenter)
        form.setVerticalSpacing(10)
        for key, label, placeholder in (
            ("map_type", "Tipo de mapa", "isla, ciudad, dungeon, hunt..."),
            ("reference", "Mapa de referencia", "ruta a .otbm o nombre del mapa"),
            ("biome", "Bioma", "Krailos, pantano, desierto, bosque..."),
            ("town", "Nombre del town", "nombre deseado"),
            ("extra", "Detalles adicionales", "rutas, montañas, naturaleza..."),
        ):
            field = QLineEdit()
            field.setPlaceholderText(placeholder)
            field.setMinimumHeight(32)
            self._fields[key] = field
            form.addRow(QLabel(label + ":"), field)
        self._level = QSpinBox()
        self._level.setRange(1, 500)
        self._level.setValue(50)
        self._level.setMinimumHeight(32)
        form.addRow(QLabel("Nivel recomendado:"), self._level)
        root.addLayout(form)

        self._checks: dict[str, QCheckBox] = {}
        options = QHBoxLayout()
        options.setAlignment(Qt.AlignCenter)
        for key, label in (("houses", "Casas"), ("temple", "Templo"), ("quest", "Quest"), ("shops", "Tiendas"), ("depots", "Depots")):
            check = QCheckBox(label)
            self._checks[key] = check
            options.addWidget(check)
        root.addLayout(options)

        root.addWidget(QLabel("Herramientas del equipo procedural:"))
        tools = QHBoxLayout()
        self._tools: dict[str, QCheckBox] = {}
        for key, label in (
            ("reference_scan", "Estudiar referencia"),
            ("asset_catalog", "Catálogo + satellites"),
            ("minimap_first", "Trazar minimapa"),
            ("biome_profile", "Perfil CipSoft"),
            ("border_solver", "Grounds + borders"),
            ("playability_qa", "QA jugabilidad"),
            ("viewport_review", "Revisar viewport"),
            ("vision_model", "IA visual opcional"),
        ):
            check = QCheckBox(label)
            check.setChecked(True)
            self._tools[key] = check
            tools.addWidget(check)
        root.addLayout(tools)

        root.addWidget(QLabel("Prompt generado:"))
        self._output = QTextEdit()
        self._output.setReadOnly(True)
        self._output.setPlaceholderText("Pulsa «Generar prompt» para construirlo.")
        root.addWidget(self._output, 1)

        actions = QHBoxLayout()
        self._generate = QPushButton("Generar prompt")
        self._generate.clicked.connect(self._generate_prompt)
        self._clear = QPushButton("Limpiar campos")
        self._clear.clicked.connect(self._clear_fields)
        self._delete = QPushButton("Borrar prompt")
        self._delete.clicked.connect(self._output.clear)
        self._copy = QPushButton("Copiar prompt")
        self._copy.clicked.connect(self._copy_prompt)
        for button in (self._generate, self._clear, self._delete, self._copy):
            button.setMinimumHeight(36)
            actions.addWidget(button)
        root.addLayout(actions)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.close)
        root.addWidget(close)

    def generated_prompt(self) -> str:
        values = {key: field.text().strip() for key, field in self._fields.items()}
        features = [label for key, label in (("houses", "casas"), ("temple", "templo"), ("quest", "quest"), ("shops", "tiendas"), ("depots", "depots")) if self._checks[key].isChecked()]
        reference = values["reference"] or "solicitar al usuario una ruta de mapa de referencia"
        active_tools = [key for key, checkbox in self._tools.items() if checkbox.isChecked()]
        return (
            "Diseña un mapa nuevo, único y jugable mediante el pipeline procedural certificado. "
            f"Tipo: {values['map_type'] or 'no especificado'}. Referencia: {reference}. "
            f"Bioma: {values['biome'] or 'no especificado'}. Nivel: {self._level.value()}. "
            f"Town: {values['town'] or 'sin nombre'}. Elementos solicitados: {', '.join(features) or 'ninguno'}. "
            f"Detalles: {values['extra'] or 'ninguno'}. "
            f"Herramientas activas del equipo: {', '.join(active_tools)}. "
            "El Procedural coordina estas herramientas y el modelo local/IA solo propone decisiones semánticas. "
            "Primero estudia la referencia y la base de datos; extrae nombres, IDs oficiales, "
            "plantillas y satellites desde appearances.dat, catalog-content.json, map-*.dat, "
            "staticmapdata-*.dat y staticdata-*.dat. Trabaja floors 0 a 15, aplica grounds, "
            "borders, montañas, naturaleza y complementos en orden, valida que no haya objetos "
            "en agua, bordes o interior de montañas, valida rutas y conexiones verticales, "
            "no inventes IDs y materializa solo mediante Core certificado. "
            "Orden obligatorio: trazar primero una silueta de minimapa con colores oficiales RME; "
            "después rellenarla con grounds, borders y assets resueltos por catálogo/satellites; "
            "finalmente revisar conectividad, floors, colisiones, objetos en agua y viewport. "
            "Si faltan detalles visuales, informa incertidumbre y crea una variante original coherente."
        )

    def _generate_prompt(self) -> None:
        self._output.setPlainText(self.generated_prompt())

    def _clear_fields(self) -> None:
        for field in self._fields.values():
            field.clear()
        for check in self._checks.values():
            check.setChecked(False)
        for check in self._tools.values():
            check.setChecked(True)
        self._level.setValue(50)
        self._output.clear()

    def _copy_prompt(self) -> None:
        prompt = self._output.toPlainText().strip()
        if not prompt:
            QMessageBox.information(self, "Prompter", "Genera primero el prompt.")
            return
        QApplication.clipboard().setText(prompt)
