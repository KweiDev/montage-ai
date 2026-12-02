"""Deterministically generate the current wire contracts and TypeScript types."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packages" / "contracts"
OUT.mkdir(parents=True, exist_ok=True)


def obj(required=(), **properties):
    return {"type": "object", "additionalProperties": False,
            "required": list(required), "properties": properties}


def arr(items):
    return {"type": "array", "items": items}


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


S = {"type": "string"}
I = {"type": "integer"}
B = {"type": "boolean"}
N = {"type": "number"}
ID = {"type": "string", "format": "uuid"}
HASH = {"type": "string", "pattern": "^[a-f0-9]{64}$"}
T = {"type": "string", "format": "date-time"}
def nullable(shape): return {"anyOf": [shape, {"type": "null"}]}
def en(*values): return {"type": "string", "enum": list(values)}

schemas = {
    "Rect": obj(("x", "y", "w", "h"), **{k: {"type": "number", "minimum": 0, "maximum": 1} for k in ("x", "y", "w", "h")}),
    "Error": obj(("code", "message"), code=S, message=S, field=S, retryable=B),
    "Session": obj(("token", "expires_at"), token=S, expires_at=T),
    "SessionBootstrapInput": obj(("bootstrap_nonce",), bootstrap_nonce=S),
    "SourceImage": obj(("image_id", "origin", "image_index", "width", "height"), image_id=ID, product_id=ID, origin=en("crawler", "local_upload"), image_index=I, image_role=en("main", "detail", "upload"), width=I, height=I, asset_url=S, created_at=T, annotated=B, reviewed=B, archived=B, product_title=nullable(S), product_url=nullable(S), store_name=nullable(S), ledger_state=nullable(S), warning_code=nullable(S), product_image_count=I),
    "SourceProduct": obj(("product_id", "platform_id", "images"), product_id=ID, platform_id=S, title=S, images=arr(ref("SourceImage"))),
    "Region": obj(("region_id", "image_id", "rect", "category", "revision", "is_permanent"), region_id=ID, image_id=ID, rect=ref("Rect"), category=en("garment", "collar", "cuff", "hem", "pattern", "fabric", "trim", "pocket", "other"), label=S, is_permanent=B, revision=I),
    "RegionInput": obj(("rect", "category"), rect=ref("Rect"), category=en("garment", "collar", "cuff", "hem", "pattern", "fabric", "trim", "pocket", "other"), label=S, is_permanent=B),
    "BaseAsset": obj(("base_asset_id", "kind", "label"), base_asset_id=ID, kind=en("template", "garment"), category=en("vest", "short_sleeve_tee", "long_sleeve_tee", "sweatshirt", "sweater", "coat", "shirt", "skirt", "pants", "dress", "other"), hooded=B, label=S, is_permanent=B, asset_url=S, back_asset_url=S, revision=I),
    "Placement": obj(("placement_id", "region_id", "target_view", "rect", "mode", "scope", "revision"), placement_id=ID, region_id=ID, target_view=en("front", "back"), rect=ref("Rect"), mode=en("detail", "fabric"), scope=en("region", "whole"), instruction=S, z_index=I, revision=I, symmetry_pair_id=ID),
    "PlacementInput": obj(("region_id", "target_view", "rect", "mode", "scope"), region_id=ID, target_view=en("front", "back"), rect=ref("Rect"), mode=en("detail", "fabric"), scope=en("region", "whole"), instruction=S, z_index=I),
    "PlacementPair": obj(("pair_id", "placements"), pair_id=ID, placements=arr(ref("Placement"))),
    "StyleTask": obj(("task_id", "name", "category", "gender", "age_band", "launch_season", "view_mode", "state", "revision"), task_id=ID, name=S, category=en("vest", "short_sleeve_tee", "long_sleeve_tee", "sweatshirt", "sweater", "coat", "shirt", "skirt", "pants", "dress", "other"), gender=en("girl", "boy", "unisex"), age_band=en("small", "medium", "large"), launch_season=en("spring_autumn", "summer", "winter"), view_mode=en("front", "front_back"), base_asset_id=ID, garment_instruction=S, state=en("draft", "ready", "archived"), revision=I, placements=arr(ref("Placement"))),
    "StyleTaskInput": obj(("name", "category", "gender", "age_band", "launch_season", "view_mode"), name=S, category=en("vest", "short_sleeve_tee", "long_sleeve_tee", "sweatshirt", "sweater", "coat", "shirt", "skirt", "pants", "dress", "other"), gender=en("girl", "boy", "unisex"), age_band=en("small", "medium", "large"), launch_season=en("spring_autumn", "summer", "winter"), view_mode=en("front", "front_back"), base_asset_id=ID, garment_instruction=S),
    "DeleteStyleTaskResult": obj(("task_id", "deleted", "files_failed_to_remove"), task_id=ID, deleted=B, files_failed_to_remove=I),
    "RefineRegion": obj(("label", "rect", "instruction"), label=S, rect=ref("Rect"), instruction=S),
    "PreviewInput": obj(("task_id",), task_id=ID, parent_version_id=ID, overall_instruction=S, regions=arr(ref("RefineRegion"))),
    "Preview": obj(("preview_id", "input_hash", "task_revision", "prompt_text", "reference_urls", "expires_at"), preview_id=ID, input_hash=HASH, task_revision=I, prompt_text=S, reference_urls=arr(S), expires_at=T),
    "GenerateInput": obj(("preview_id", "input_hash", "provider_id", "model_id"), preview_id=ID, input_hash=HASH, provider_id=S, model_id=S),
    "Job": obj(("job_id", "kind", "status"), job_id=ID, platform_id=S, kind=en("generate", "refine", "backup", "restore"), status=en("queued", "running", "waiting_user", "paused", "partial", "succeeded", "failed", "cancelled", "outcome_unknown"), progress=N, reason_code=S, created_at=T, updated_at=T),
    "DesignVersion": obj(("version_id", "task_id", "version_number", "image_url", "created_at"), version_id=ID, task_id=ID, parent_version_id=ID, version_number=I, image_url=S, created_at=T),
    "ProviderCapability": obj(("provider_id", "model_id", "available", "supports_reference_images", "supports_edit"), provider_id=S, model_id=S, available=B, supports_reference_images=B, supports_edit=B, reason=S, max_reference_images=I),
    "ProviderConfigInput": obj(("provider_id", "model_id", "api_key"), provider_id=S, model_id=S, api_key=S),
    "BackupInfo": obj(("backup_id", "created_at", "size_bytes"), backup_id=ID, created_at=T, size_bytes=I),
    "Dashboard": obj(("inbox_images", "library_assets", "active_tasks", "sources"), inbox_images=I, library_assets=I, active_tasks=I),
    "HomeMetric": obj(("month", "week"), month=I, week=I),
    "HomeMetrics": obj(("result_tasks", "archived_images", "detail_materials"),
        result_tasks=ref("HomeMetric"), archived_images=ref("HomeMetric"),
        detail_materials=ref("HomeMetric")),
    "HomeResult": obj(("task_id", "task_name", "category", "version_id",
                       "version_number", "created_at", "asset_url"),
        task_id=ID, task_name=S, category=S, version_id=ID,
        version_number=I, created_at=T, asset_url=S),
    "HomeActivityDay": obj(("date", "events"), date={"type":"string","format":"date"}, events=I),
    "HomeEvent": obj(("kind", "created_at", "label", "task_id"),
        kind=en("result", "image", "material"), created_at=T, label=S,
        task_id=nullable(ID)),
    "HomeContinueTask": obj(("task_id", "name"), task_id=ID, name=S),
    "HomeSummary": obj(("month", "week_start", "timezone_offset", "metrics",
                        "recent_results", "week_activity", "active_days",
                        "recent_events", "continue_task", "pending_images"),
        month=S, week_start={"type":"string","format":"date"}, timezone_offset=S,
        metrics=ref("HomeMetrics"), recent_results=arr(ref("HomeResult")),
        week_activity=arr(ref("HomeActivityDay")), active_days=I,
        recent_events=arr(ref("HomeEvent")),
        continue_task=nullable(ref("HomeContinueTask")), pending_images=I),
    "HistoryRecord": obj(("job_id", "kind", "status", "created_at"), job_id=ID, kind=S, status=S, task_id=ID, provider_id=S, model_id=S, reported_usage=S, created_at=T),
    "BackupCounts": obj((), collection_source=I, source_product=I, source_image=I,
        region_asset=I, design_task=I, design_version=I),
    "BackupFile": obj(("path", "size", "sha256", "role"), path=S, size=I,
        sha256=HASH, role=S),
    "BackupManifest": obj(("format_version", "created_at", "app_version", "schema_version", "db_counts", "files"),
        format_version=I, created_at=T, app_version=S, schema_version=S,
        db_counts=ref("BackupCounts"), files=arr(ref("BackupFile"))),
    "BackupExport": obj(("backup_id", "manifest", "download_url"), backup_id=S,
        manifest=ref("BackupManifest"), download_url=S),
    "BackupValidation": obj(("validation_id", "manifest", "archive_sha256", "size_bytes", "options"),
        validation_id=S, manifest=ref("BackupManifest"), archive_sha256=HASH,
        size_bytes=I, options=arr(en("new", "replace"))),
    "BackupRestoreInput": obj(("validation_id", "archive_sha256", "mode", "confirm"),
        validation_id=S, archive_sha256=HASH, mode=en("new", "replace"), confirm=B),
    "BackupRestoreResult": obj(("restored", "restart_required", "mode", "db_counts", "rollback_available", "relogin_required", "provider_key_required"),
        restored=B, restart_required=B, mode=en("new", "replace"), db_counts=ref("BackupCounts"),
        rollback_available=B, relogin_required=B, provider_key_required=B),
}

# Stage 4 wire objects. Earlier draft generation types above are retained only
# for consumers of the initial planning contract; these are the live routes.
schemas.update({
    "ImageProviderInput": obj(("model_id",), model_id=S, api_key=S, base_url=S, endpoint_profile=S),
    "ImageProvider": obj(("provider_id", "model_id", "configured", "revision"),
                         provider_id=S, model_id=S, configured=B, revision=I,
                         base_url=S, endpoint_profile=S),
    "ImagePreviewInput": obj(("provider_id", "model_id"), provider_id=S, model_id=S),
    "ImageRefineRegion": obj(("rect", "instruction"), rect=ref("Rect"), instruction=S),
    "ImageRefineInput": obj(("provider_id", "model_id", "parent_version_id"),
                            provider_id=S, model_id=S, parent_version_id=ID,
                            overall_instruction=S, regions=arr(ref("ImageRefineRegion"))),
    "ImagePreviewAsset": obj(("asset_id", "url"), asset_id=ID, url=S),
    "ImagePreviewAssets": obj((), base=ref("ImagePreviewAsset"), guide=ref("ImagePreviewAsset"),
                               source_board=ref("ImagePreviewAsset")),
    "ImagePreview": obj(("preview_id", "task_id", "operation", "input_hash", "prompt_version",
                         "prompt_text", "provider_id", "model_id", "warnings", "assets", "expires_at"),
                        preview_id=ID, task_id=ID, operation=en("generate", "refine"),
                        input_hash=HASH, prompt_version=S, prompt_text=S, provider_id=S,
                        model_id=S, warnings=arr(S),
                        reference_mode=en("guide", "seedream_bbox"),
                        assets=ref("ImagePreviewAssets"), expires_at=T),
    "ImageSubmitInput": obj(("preview_id", "input_hash"), preview_id=ID, input_hash=HASH),
    "ImageJob": obj(("job_id", "task_id", "preview_id", "operation", "provider_id", "model_id",
                     "status", "created_at", "updated_at"), job_id=ID, task_id=ID, preview_id=ID,
                    operation=en("generate", "refine"), provider_id=S, model_id=S,
                    status=en("queued", "running", "succeeded", "failed", "outcome_unknown"),
                    created_at=T, updated_at=T, finished_at=T, error_code=S),
    "ImageResultVersion": obj(("version_id", "task_id", "version_number", "generation_job_id",
                               "created_at", "provider_id", "model_id", "operation", "sha256",
                               "width", "height", "usable"),
                              version_id=ID, task_id=ID, version_number=I, generation_job_id=ID,
                              created_at=T, provider_id=S, model_id=S,
                              operation=en("generate", "refine"), sha256=HASH,
                              width=I, height=I, usable=B, parent_version_id=ID),
})

paths = {}
def add(path, method, operation, response, request=None, params=(), binary=False, idempotent=False, matched=False):
    parameters = [{"name": p, "in": "path", "required": True, "schema": S if p == "platform_id" else ID} for p in params]
    if idempotent:
        parameters.append({"name": "Idempotency-Key", "in": "header", "required": True, "schema": ID})
    if matched:
        parameters.append({"name": "If-Match", "in": "header", "required": True, "schema": I})
    op = {"operationId": operation, "tags": [path.split('/')[3] if len(path.split('/')) > 3 else "system"],
          "parameters": parameters, "responses": {}}
    if request:
        op["requestBody"] = {"required": True, "content": {"application/json": {"schema": ref(request)}}}
    if binary:
        media_type = "image/png" if operation == "viewImage" else "application/octet-stream"
        op["responses"]["200"] = {"description": "binary content", "content": {media_type: {"schema": {"type": "string", "format": "binary"}}}}
    else:
        shape = ref(response) if response in schemas else arr(ref(response[2:-2]))
        op["responses"]["200" if method == "get" else "201" if method == "post" else "200"] = {"description": "success", "content": {"application/json": {"schema": shape}}}
    for code in (400, 401, 404, 409, 412, 422, 503):
        op["responses"][str(code)] = {"description": "structured error", "content": {"application/json": {"schema": ref("Error")}}}
    paths.setdefault(path, {})[method] = op

add('/api/v1/session', 'post', 'startSession', 'Session', request='SessionBootstrapInput')
add('/api/v1/dashboard', 'get', 'getDashboard', 'Dashboard')
add('/api/v1/home', 'get', 'getHomeSummary', 'HomeSummary')
add('/api/v1/inbox/images', 'get', 'listInboxImages', '[[SourceImage]]')
add('/api/v1/uploads', 'post', 'uploadImage', 'SourceImage')
paths['/api/v1/uploads']['post']['requestBody'] = {"required": True, "content": {"multipart/form-data": {"schema": obj(("file",), file={"type":"string","format":"binary"})}}}
add('/api/v1/products/{product_id}', 'get', 'getProduct', 'SourceProduct', params=('product_id',))
add('/api/v1/images/{image_id}/asset', 'get', 'viewImage', 'SourceImage', params=('image_id',), binary=True)
add('/api/v1/images/{image_id}/download', 'get', 'downloadImage', 'SourceImage', params=('image_id',), binary=True)
add('/api/v1/images/{image_id}', 'delete', 'deleteInboxImage', 'SourceImage', params=('image_id',), matched=True)
add('/api/v1/images/{image_id}/regions', 'get', 'listImageRegions', '[[Region]]', params=('image_id',))
add('/api/v1/images/{image_id}/regions', 'post', 'createRegion', 'Region', request='RegionInput', params=('image_id',))
add('/api/v1/images/{image_id}/region-preview', 'post', 'previewUnsavedRegion', 'Rect',
    request='Rect', params=('image_id',), binary=True)
paths['/api/v1/images/{image_id}/region-preview']['post']['responses']['200']['content'] = {
    'image/png': {'schema': {'type':'string','format':'binary'}}}
add('/api/v1/regions/{region_id}', 'patch', 'updateRegion', 'Region', request='RegionInput', params=('region_id',), matched=True)
add('/api/v1/regions/{region_id}', 'delete', 'deleteRegion', 'Region', params=('region_id',), matched=True)
add('/api/v1/library/bases', 'get', 'listBaseAssets', '[[BaseAsset]]')
add('/api/v1/library/details', 'get', 'listDetailAssets', '[[Region]]')
add('/api/v1/style-tasks', 'get', 'listStyleTasks', '[[StyleTask]]')
add('/api/v1/style-tasks', 'post', 'createStyleTask', 'StyleTask', request='StyleTaskInput')
add('/api/v1/style-tasks/{task_id}', 'get', 'getStyleTask', 'StyleTask', params=('task_id',))
add('/api/v1/style-tasks/{task_id}', 'patch', 'updateStyleTask', 'StyleTask', request='StyleTaskInput', params=('task_id',), matched=True)
add('/api/v1/style-tasks/{task_id}', 'delete', 'deleteStyleTask', 'DeleteStyleTaskResult', params=('task_id',), matched=True)
add('/api/v1/style-tasks/{task_id}/placements', 'post', 'createPlacement', 'Placement', request='PlacementInput', params=('task_id',))
add('/api/v1/style-tasks/{task_id}/placements/symmetric', 'post', 'createSymmetricPlacements', 'PlacementPair', request='PlacementInput', params=('task_id',))
add('/api/v1/style-tasks/{task_id}/placements/{placement_id}', 'patch', 'updatePlacement', 'Placement', request='PlacementInput', params=('task_id','placement_id'), matched=True)
add('/api/v1/style-tasks/{task_id}/placements/{placement_id}', 'delete', 'deletePlacement', 'Placement', params=('task_id','placement_id'), matched=True)
add('/api/v1/style-tasks/{task_id}/placements/{placement_id}/unlink', 'post', 'unlinkSymmetricPlacements', 'Placement', params=('task_id','placement_id'), matched=True)
add('/api/v1/providers', 'get', 'listImageProviders', '[[ImageProvider]]')
add('/api/v1/providers/{provider_id}', 'put', 'configureImageProvider', 'ImageProvider',
    request='ImageProviderInput', params=('provider_id',))
add('/api/v1/style-tasks/{task_id}/generation-previews', 'post', 'createImagePreview',
    'ImagePreview', request='ImagePreviewInput', params=('task_id',))
add('/api/v1/style-tasks/{task_id}/refine-previews', 'post', 'createImageRefinePreview',
    'ImagePreview', request='ImageRefineInput', params=('task_id',))
add('/api/v1/generation-previews/{preview_id}/assets/{asset_id}', 'get', 'viewImagePreviewAsset',
    'ImagePreviewAsset', params=('preview_id','asset_id'), binary=True)
add('/api/v1/generation-jobs', 'post', 'submitGeneration', 'ImageJob',
    request='ImageSubmitInput', idempotent=True)
add('/api/v1/generation-jobs/{job_id}', 'get', 'getGenerationJob', 'ImageJob', params=('job_id',))
add('/api/v1/style-tasks/{task_id}/results', 'get', 'listImageResults',
    '[[ImageResultVersion]]', params=('task_id',))
add('/api/v1/result-versions/{version_id}/asset', 'get', 'viewImageResult',
    'ImageResultVersion', params=('version_id',), binary=True)
add('/api/v1/result-versions/{version_id}/download', 'get', 'downloadImageResult',
    'ImageResultVersion', params=('version_id',), binary=True)
add('/api/v1/jobs/{job_id}', 'get', 'getJob', 'Job', params=('job_id',))
add('/api/v1/jobs/{job_id}/cancel', 'post', 'cancelJob', 'Job', params=('job_id',), idempotent=True)
add('/api/v1/jobs/{job_id}/resume', 'post', 'resumeJob', 'Job', params=('job_id',), idempotent=True)
add('/api/v1/history', 'get', 'listHistory', '[[HistoryRecord]]')
add('/api/v1/backups/export', 'post', 'exportBackup', 'BackupExport')
add('/api/v1/backups/{backup_id}/download', 'get', 'downloadBackup', 'BackupInfo', params=('backup_id',), binary=True)
add('/api/v1/backups/validate', 'post', 'validateBackup', 'BackupValidation')
paths['/api/v1/backups/validate']['post']['requestBody'] = {"required": True, "content": {
    "multipart/form-data": {"schema": obj(("file",), file={"type":"string", "format":"binary"})}}}
add('/api/v1/backups/restore', 'post', 'restoreBackup', 'BackupRestoreResult', request='BackupRestoreInput')
for path in ('/api/v1/backups/export', '/api/v1/backups/validate', '/api/v1/backups/restore'):
    paths[path]['post']['responses']['200'] = paths[path]['post']['responses'].pop('201')

api = {"openapi": "3.1.0", "info": {"title": "Montage Local API", "version": "0.4.0-stage4"},
       "servers": [{"url": "http://127.0.0.1:{port}", "variables": {"port": {"default": "8765"}}}],
       "security": [{"LocalSession": []}], "paths": paths,
       "components": {"securitySchemes": {"LocalSession": {"type": "http", "scheme": "bearer"}}, "schemas": schemas}}
api['paths']['/api/v1/session']['post']['security'] = []
(OUT / 'openapi.json').write_text(json.dumps(api, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def ts_type(schema):
    if '$ref' in schema: return schema['$ref'].split('/')[-1]
    if 'anyOf' in schema: return ' | '.join(ts_type(item) for item in schema['anyOf'])
    if 'enum' in schema: return ' | '.join(json.dumps(x) for x in schema['enum'])
    typ = schema.get('type')
    if typ == 'array': return ts_type(schema['items']) + '[]'
    if typ == 'object':
        required = set(schema.get('required', []))
        return '{ ' + ' '.join(f'{k}{"" if k in required else "?"}: {ts_type(v)};' for k, v in schema.get('properties', {}).items()) + ' }'
    return {'integer': 'number', 'number': 'number', 'boolean': 'boolean', 'string': 'string', 'null': 'null'}.get(typ, 'unknown')


ts = ['// Generated by montage/tools/build_contracts.py. Do not edit by hand.', '']
for name, schema in schemas.items(): ts.append(f'export type {name} = {ts_type(schema)};')
(OUT / 'types.ts').write_text('\n'.join(ts) + '\n', encoding='utf-8')

print('Generated OpenAPI and TypeScript contracts')
