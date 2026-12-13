from panels.metadata_records_panel import MetadataRecordDock


class HousesPanelDock(MetadataRecordDock):
    def __init__(self, services, parent=None) -> None:
        super().__init__("Houses", "houses", services, parent)
        self.setObjectName("dock_houses")
