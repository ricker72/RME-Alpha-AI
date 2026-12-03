from panels.metadata_records_panel import MetadataRecordDock


class NpcsPanelDock(MetadataRecordDock):
    def __init__(self, services, parent=None) -> None:
        super().__init__("NPCs", "npcs", services, parent)
        self.setObjectName("dock_npcs")
