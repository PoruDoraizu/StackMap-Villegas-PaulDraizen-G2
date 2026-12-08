from django.apps import AppConfig


class MicrocredentialsConfig(AppConfig):
    name = 'microcredentials'

    def ready(self):
        from stackmap.file_cleanup import track_file_field

        track_file_field(self.get_model("Microcredential"), "evidence")
