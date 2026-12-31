import ckan.plugins as plugins
import ckan.plugins.toolkit as toolkit
from ckan.lib.plugins import DefaultTranslation

from ckanext.freshfiles import actions, auth, cli, fetch, new_resource, views
from ckanext.freshfiles.model import forget


def allowed_origins_validator(value):
    """Validator of the allowed origins, editable from the admin config page."""
    try:
        return fetch.clean_origins(value)
    except ValueError as exc:
        raise toolkit.Invalid(
            toolkit._("Write ALL or sites as https://host, separated by spaces. Not valid: {item}").format(item=exc)
        )


class FreshfilesPlugin(plugins.SingletonPlugin, DefaultTranslation):
    plugins.implements(plugins.ITranslation)
    plugins.implements(plugins.IConfigurer)
    plugins.implements(plugins.IActions)
    plugins.implements(plugins.IAuthFunctions)
    plugins.implements(plugins.IBlueprint)
    plugins.implements(plugins.IClick)
    plugins.implements(plugins.IResourceController, inherit=True)

    # IConfigurer

    def update_config(self, config_):
        toolkit.add_template_directory(config_, "templates")
        toolkit.add_resource("assets", "ckanext-freshfiles")

    def update_config_schema(self, schema):
        """Let sysadmins change the allowed origins without a deploy."""
        schema[fetch.ORIGINS_OPTION] = [toolkit.get_validator("ignore_missing"), allowed_origins_validator]
        return schema

    # IActions

    def get_actions(self):
        return actions.get_actions()

    # IAuthFunctions

    def get_auth_functions(self):
        return auth.get_auth_functions()

    # IBlueprint

    def get_blueprint(self):
        return [views.freshfiles]

    # IClick

    def get_commands(self):
        return cli.get_commands()

    # IResourceController

    def before_resource_create(self, context, resource):
        """Take the private source out of a new resource before it is saved."""
        new_resource.take_source(context, resource)

    def after_resource_create(self, context, resource):
        """Save the source taken from the new resource and download its file."""
        new_resource.save_source(context, resource)

    def before_resource_update(self, context, current, resource):
        """The source of an existing resource is managed in its own tab."""
        new_resource.drop_fields(resource)

    def before_resource_delete(self, context, resource, resources):
        """Forget the source of a deleted resource (same transaction as the delete)."""
        forget(resource["id"], context["session"])
