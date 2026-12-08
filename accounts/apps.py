from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = 'accounts'

    def ready(self):
        from stackmap.file_cleanup import track_file_field

        track_file_field(self.get_model("User"), "profile_photo")
