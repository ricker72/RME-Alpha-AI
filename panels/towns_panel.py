from panels.metadata_records_panel import MetadataRecordDock


class TownsPanelDock(MetadataRecordDock):
    def __init__(self, services, parent=None) -> None:
        super().__init__("Towns", "towns", services, parent)
        self.setObjectName("dock_towns")
