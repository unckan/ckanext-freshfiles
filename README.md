# ckanext-freshfiles

Keep uploaded CKAN resources fresh from a private source URL.

Some files are produced by another system (a BI server, a report endpoint, an
internal export) and published in CKAN by uploading them again and again.  
Some users don't want to maintain a script to push them via CKAN API.  

This is what an editor sees: a new tab, **Automatic update**, in the pages
to manage a resource. There they set where the file comes from and how often
to look for changes, and they see the result of the latest checks. In this
example the source is a report that needs a token: once saved, the token is
never shown again.

![The Automatic update tab of a resource](docs/img/resource-tab.png)

With this extension an editor tells CKAN where the file comes from, and CKAN
does the rest:

- Each resource can have a **source URL**. It is private: it is stored outside
  the resource, never returned by `resource_show` / `package_show`, and only
  editors of the resource can see or change it.
- A scheduled command downloads the source. **Only if the content changed**
  the file of the resource is replaced, as if an editor had uploaded it. If
  nothing changed the resource is not touched and no activity is recorded.
- For visitors the resource is a normal CKAN file: downloads never hit the
  source system.
- Sysadmins get one page with every connection, its status and its last error.

The screenshots use the Midnight Blue theme of CKAN 2.12. The pages work the
same with the classic theme.

It does not depend on the DataStore, XLoader or scheming. Replacing the file
is a regular upload, so whatever loads your DataStore (XLoader, DataPusher or
nothing) reacts as it does to any new upload.

## Requirements

| CKAN version | Compatible? |
|--------------|-------------|
| 2.11         | yes         |
| 2.12         | yes, with the classic uploader and with the new file storages |

The tests run on both versions.

## Installation

```bash
pip install -e git+https://github.com/unckan/ckanext-freshfiles.git#egg=ckanext-freshfiles
```

Add `freshfiles` to `ckan.plugins`, create its table and schedule the command:

```bash
ckan -c ckan.ini db upgrade -p freshfiles

# cron: once a day is enough, each source has its own frequency
0 5 * * *  ckan -c /path/to/ckan.ini freshfiles run
```

## Using it

Editors: open a resource, **Manage**, tab **Automatic update**. Set the source
URL, how often to check it (daily, weekly, monthly) and, if needed, private
headers. *Check now* runs it right away; *Turn off* stops the updates and
keeps the current file.

A new resource can be created this way from the start: in the form of a new
resource choose *Link* and open **Update automatically from another system**.
The source URL goes in that block, not in the public link field, and the file
is downloaded when the resource is saved.

![The block in the form of a new resource](docs/img/new-resource.png)

When a check finds new content, the file is replaced and the dataset gets
one entry in its activity stream, *updated the dataset*, in the name of the
editor who configured the source. Checks that find no changes leave nothing
there. In this example two resources changed in the same run; the entry
about a resource view comes from the DataStore loader, which reacted to the
new file as it does to any upload.

![A detected change in the activity stream of the dataset](docs/img/activity.png)

The file keeps its name, so the *Changes* page of that entry has no field
to compare; the latest checks of each resource are in its Automatic update
tab.

Sysadmins: **Admin > Automatic updates** lists every source of the portal,
errors first. This page is only for them: it is the place to see at a glance
which connections work, which ones failed and why. Each resource links to its
Automatic update tab. The source is shown without its token.

![The Automatic updates page for sysadmins](docs/img/admin.png)

Commands:

```bash
ckan freshfiles run            # check the sources that are due (cron)
ckan freshfiles run --all      # check all of them now
ckan freshfiles check <resource id>
```

### New API endpoints

Everything the pages do is also available in the CKAN action API:
`freshfiles_source_show`, `freshfiles_source_save`,
`freshfiles_source_delete`, `freshfiles_source_check`,
`freshfiles_check_list` and `freshfiles_source_list`. Parameters, permissions
and examples are in [docs/api.md](docs/api.md), with how to create a
resource that updates itself through `resource_create`.

Every check is recorded (date, result and error if any). The tab shows the
latest ones and `freshfiles_check_list` returns them; the newest 100 per
resource are kept. Turning the automatic update off deletes that history.

## Sources that need a token or a password

Two ways, both private:

- **In the URL** (`https://host/report.csv?token=...`): nothing special to do.
  The whole URL is private, and once saved the values of its query string are
  hidden even from editors (`?token=***`). Listings for sysadmins show it
  without the query string.
- **In headers** (`Authorization: Bearer ...`, `X-Api-Key: ...`, or
  `Authorization: Basic ...`): write them in *Private headers*, one per line.
  They are write-only: once saved, only their names are shown. They are sent
  to the source site only, not to another site it may redirect to.

Stored errors never include the URL or the headers. Both are kept in the
database as plain text, like the rest of CKAN's configuration secrets, so
protect database dumps accordingly.

## Config settings

```ini
# Sites the portal may download from, space separated. Each item is ALL or
# an origin as scheme://host[:port].
# - ALL (default): any public site. Private, loopback and link-local
#   addresses are refused so editors cannot reach the internal network.
# - A listed origin is always accepted, also when it is internal.
# - Without ALL, only the listed origins are accepted.
# Sysadmins can also change it without a deploy, in /ckan-admin/config.
ckanext.freshfiles.allowed_origins = ALL http://10.0.0.5:8080

# Largest file to download, in MB. Default: ckan.max_resource_size
ckanext.freshfiles.max_size_mb = 50

# Seconds to wait for the source while downloading. Default: 60
ckanext.freshfiles.timeout = 60
```

## What happens when

| Situation | Result |
|-----------|--------|
| Source has the same content | Nothing changes. Status "No changes". |
| Source changed | File replaced, `last_modified` updated, activity recorded, DataStore loaders triggered. |
| Source down, HTTP error, too big, empty | Current file is kept. Status "Error" with the reason; retried on the next due date. |
| Resource is a link when the source is set | The first check turns it into an uploaded file. |
| Resource deleted | Its source is forgotten. |

## Development

```bash
CKAN_VERSION=2.11 docker compose -p freshfiles211 -f dev/docker-compose.yml up -d
dev/test.sh 2.11        # flake8 + pytest in an isolated stack; also 2.12
```

Translations: the source strings are in English and Spanish is included.
After changing a string, in an environment with CKAN installed:

```bash
I18N=ckanext/freshfiles/i18n
pybabel extract -F babel.cfg -o $I18N/ckanext-freshfiles.pot .
pybabel update -D ckanext-freshfiles -i $I18N/ckanext-freshfiles.pot -d $I18N
# translate the new strings in $I18N/es/LC_MESSAGES/ckanext-freshfiles.po, then
pybabel compile -D ckanext-freshfiles -d $I18N
```

## License

[AGPL](https://www.gnu.org/licenses/agpl-3.0.en.html)
