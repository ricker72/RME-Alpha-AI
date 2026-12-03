from panels.metadata_records_panel import MetadataRecordDock


class SpawnsPanelDock(MetadataRecordDock):
    def __init__(self, services, parent=None) -> None:
        super().__init__("Spawns", "spawns", services, parent)
        self.setObjectName("dock_spawns")
