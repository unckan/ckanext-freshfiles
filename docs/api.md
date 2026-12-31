# New API endpoints

ckanext-freshfiles adds these actions to the CKAN action API
(`/api/3/action/<name>`). They take and return JSON like any other CKAN
action.

| Action | Method | Who can call it |
|--------|--------|-----------------|
| [`freshfiles_source_show`](#freshfiles_source_show) | GET | Editors of the resource |
| [`freshfiles_source_save`](#freshfiles_source_save) | POST | Editors of the resource |
| [`freshfiles_source_delete`](#freshfiles_source_delete) | POST | Editors of the resource |
| [`freshfiles_source_check`](#freshfiles_source_check) | POST | Editors of the resource |
| [`freshfiles_check_list`](#freshfiles_check_list) | GET | Editors of the resource |
| [`freshfiles_source_list`](#freshfiles_source_list) | GET | Sysadmins |

"Editors of the resource" means whoever is allowed to call `resource_update`
on it. Anyone else gets an authorization error.

No action ever returns a secret: the values of the query string of the
source URL come back as `***` and only the names of the private headers are
listed.

## The source object

Returned by `freshfiles_source_show`, `freshfiles_source_save` and
`freshfiles_source_check`:

```json
{
  "resource_id": "0b0c9e53-9d0b-4b0f-a6a5-0f1f3c1e2a77",
  "source_url": "https://reports.example.org/salary-scales.csv?token=***",
  "source": "https://reports.example.org/salary-scales.csv",
  "header_names": ["X-Api-Key"],
  "frequency": "monthly",
  "latest_status": "unchanged",
  "latest_error": null,
  "last_checked": "2026-12-15T10:15:02.120000",
  "last_changed": "2026-10-15T10:15:01.482000",
  "next_check": "2027-01-14T10:15:02.120000"
}
```

| Field | Meaning |
|-------|---------|
| `source_url` | The source URL with the values of its query string hidden |
| `source` | The source URL without query string |
| `header_names` | Names of the stored private headers |
| `frequency` | `daily`, `weekly` or `monthly` |
| `latest_status` | Result of the latest check: `updated`, `unchanged`, `error`, or `null` if it was never checked |
| `latest_error` | Reason of the latest error, or `null` |
| `last_checked` | When it was last checked (UTC) |
| `last_changed` | When the file of the resource was last replaced (UTC) |
| `next_check` | When it is due again (UTC); `null` means on the next scheduled run |

## Creating a resource that updates itself

There is no new action for this: `resource_create` takes three more
parameters. They are taken out before the resource is saved, so they never
become fields of the resource.

- `freshfiles_source_url`: URL to download the file from. Without it the
  other two are ignored and the resource is created as usual.
- `freshfiles_frequency` (optional): `daily`, `weekly` or `monthly`.
  Default: `weekly`.
- `freshfiles_headers` (optional): private request headers, as an object or
  as text with one `Name: value` per line.

The resource is created, its source is saved and the file is downloaded
right away. `resource_create` returns the resource as it was saved, before
that download: call `resource_show` or `freshfiles_source_show` to see the
result. Until a download succeeds, the URL of the resource is the page of
its dataset.

```bash
curl -X POST -H "Authorization: $TOKEN" -H "Content-Type: application/json" \
  https://ckan.example.org/api/3/action/resource_create \
  -d '{"package_id": "university-statistics", "name": "Staff salary scales",
       "freshfiles_source_url": "https://reports.example.org/salary-scales.csv?token=4f9c2a71",
       "freshfiles_frequency": "monthly"}'
```

These parameters only work in `resource_create`. In `resource_update` and
`resource_patch` they are ignored: the source of an existing resource is
managed with the actions below. Do not send them inside the resources of
`package_create` or `package_update`: there they would be stored as public
fields of the resource.

## freshfiles_source_show

Show the source of a resource.

- `resource_id` (required): id of the resource.

Returns the source object. Not found error if the resource has no source.

```bash
curl -H "Authorization: $TOKEN" \
  "https://ckan.example.org/api/3/action/freshfiles_source_show?resource_id=$RESOURCE_ID"
```

## freshfiles_source_save

Create or update the source of a resource.

- `resource_id` (required): id of the resource.
- `source_url` (required): URL to download the file from. Send the masked
  URL back, as `freshfiles_source_show` gives it, to keep the stored one.
- `frequency` (required): `daily`, `weekly` or `monthly`.
- `headers` (optional): private request headers, as an object or as text
  with one `Name: value` per line. Leave it out to keep the stored ones.
- `clear_headers` (optional): `true` removes the stored headers.

Returns the source object. Validation error if the URL is not allowed (see
`ckanext.freshfiles.allowed_origins`), or if the frequency or the headers
are not valid. A new source URL is checked on the next scheduled run.

```bash
curl -X POST -H "Authorization: $TOKEN" -H "Content-Type: application/json" \
  https://ckan.example.org/api/3/action/freshfiles_source_save \
  -d '{"resource_id": "'$RESOURCE_ID'",
       "source_url": "https://reports.example.org/salary-scales.csv?token=4f9c2a71",
       "frequency": "monthly",
       "headers": {"X-Api-Key": "9d1e77"}}'
```

## freshfiles_source_delete

Stop refreshing a resource and delete the history of its checks. The current
file of the resource stays as it is.

- `resource_id` (required): id of the resource.

Returns nothing.

## freshfiles_source_check

Check the source now, without waiting for the schedule, and replace the file
of the resource if its content changed.

- `resource_id` (required): id of the resource.

Returns the source object, with the result in `latest_status` and
`latest_error`. A failed download is not an API error: the call succeeds and
`latest_status` is `error`.

## freshfiles_check_list

List the checks made for a resource, newest first. The newest 100 per
resource are kept.

- `resource_id` (required): id of the resource.
- `limit` (optional): how many to return. Default: 20.

```json
[
  {"checked_at": "2026-12-15T10:15:02.120000", "status": "unchanged", "error": null},
  {"checked_at": "2026-11-15T10:15:01.907000", "status": "error", "error": "The source answered HTTP 503"},
  {"checked_at": "2026-10-15T10:15:01.482000", "status": "updated", "error": null}
]
```

## freshfiles_source_list

List every source of the portal with its status, errors first. Sysadmins
only. It takes no parameters.

Returns a list of source objects without `source_url` (only `source`, the
address without query string), each with three more fields:

| Field | Meaning |
|-------|---------|
| `resource_name` | Name of the resource |
| `package_name` | Name (slug) of its dataset |
| `package_title` | Title of its dataset |
