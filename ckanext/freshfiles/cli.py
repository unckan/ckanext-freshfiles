import click

from ckanext.freshfiles import sync
from ckanext.freshfiles.model import FreshFileSource


@click.group(short_help="Keep uploaded resources fresh from their private source.")
def freshfiles():
    pass


@freshfiles.command()
@click.option("--all", "everything", is_flag=True, help="Check every source, not only the ones that are due.")
def run(everything):
    """Check the sources that are due. Meant to be run from cron."""
    counts = {}
    for resource_id in sync.due_ids(everything):
        status = sync.check(resource_id)
        counts[status] = counts.get(status, 0) + 1
        source = FreshFileSource.get(resource_id)
        detail = f" - {source.latest_error}" if source is not None and source.latest_error else ""
        click.echo(f"{resource_id}: {status}{detail}")
    summary = ", ".join(f"{count} {status}" for status, count in sorted(counts.items())) or "nothing due"
    click.echo(f"freshfiles: {summary}")


@freshfiles.command()
@click.argument("resource_id")
def check(resource_id):
    """Check one source now."""
    if FreshFileSource.get(resource_id) is None:
        raise click.ClickException("No source for this resource")
    click.echo(sync.check(resource_id))


def get_commands():
    return [freshfiles]
