from panels.metadata_records_panel import MetadataRecordDock


class ZonesPanelDock(MetadataRecordDock):
    def __init__(self, services, parent=None) -> None:
        super().__init__("Zones", "zones", services, parent)
        self.setObjectName("dock_zones")
