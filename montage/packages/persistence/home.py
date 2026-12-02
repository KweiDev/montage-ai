"""Read-only aggregates for the local home page.

All stored timestamps are UTC. Calendar months and weeks use the computer's
local time zone, matching the browser that opens the local application.
"""
from contextlib import closing
from datetime import datetime, time, timedelta, timezone


RESULT_FROM = """FROM design_version v
    JOIN design_task t ON t.task_id=v.task_id
    JOIN file_asset a ON a.asset_id=v.image_asset_id
    WHERE t.archived_at IS NULL AND a.missing_at IS NULL"""
IMAGE_FROM = """FROM source_image i
    WHERE i.deleted_at IS NULL AND i.archived_at IS NOT NULL"""
MATERIAL_FROM = """FROM region_asset r
    JOIN source_image i ON i.image_id=r.image_id
    WHERE r.deleted_at IS NULL AND r.category<>'garment'
      AND (i.material_asset_id IS NOT NULL OR i.deleted_at IS NULL)"""


def _midnight(day, tz, device_local):
    value = datetime.combine(day, time.min)
    return (value if device_local else value.replace(tzinfo=tz)).astimezone(timezone.utc)


def _utc(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _local_date(value, tz, device_local):
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (instant.astimezone() if device_local else instant.astimezone(tz)).date().isoformat()


class HomeRepository:
    def __init__(self, database):
        self.db = database

    def summary(self, now=None):
        device_local = now is None
        now = now or datetime.now().astimezone()
        if now.tzinfo is None:
            raise ValueError("home summary requires an aware time")
        tz = now.tzinfo
        today = now.date()
        month_start = today.replace(day=1)
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        week_start = today - timedelta(days=today.weekday())
        month_bounds = (_utc(_midnight(month_start, tz, device_local)),
                        _utc(min(_midnight(next_month, tz, device_local), now.astimezone(timezone.utc))))
        week_bounds = (_utc(_midnight(week_start, tz, device_local)), _utc(now))
        span = "julianday({column}) >= julianday(?) AND julianday({column}) < julianday(?)"

        with closing(self.db.connect()) as conn:
            def count(select, source, column, bounds):
                return conn.execute(f"SELECT {select} {source} AND {span.format(column=column)}", bounds).fetchone()[0]

            metrics = {
                "result_tasks": {
                    "month": count("COUNT(DISTINCT v.task_id)", RESULT_FROM, "v.created_at", month_bounds),
                    "week": count("COUNT(DISTINCT v.task_id)", RESULT_FROM, "v.created_at", week_bounds),
                },
                "archived_images": {
                    "month": count("COUNT(*)", IMAGE_FROM, "i.archived_at", month_bounds),
                    "week": count("COUNT(*)", IMAGE_FROM, "i.archived_at", week_bounds),
                },
                "detail_materials": {
                    "month": count("COUNT(*)", MATERIAL_FROM, "r.created_at", month_bounds),
                    "week": count("COUNT(*)", MATERIAL_FROM, "r.created_at", week_bounds),
                },
            }
            results = [dict(row) for row in conn.execute(f"""
                SELECT task_id,task_name,category,version_id,version_number,created_at
                FROM (
                    SELECT t.task_id,t.name AS task_name,t.category,v.version_id,
                        v.version_number,v.created_at,
                        ROW_NUMBER() OVER (PARTITION BY t.task_id
                            ORDER BY julianday(v.created_at) DESC,v.version_number DESC) AS position
                    {RESULT_FROM} AND julianday(v.created_at) < julianday(?)
                ) WHERE position=1
                ORDER BY julianday(created_at) DESC,version_id DESC LIMIT 3""",
                (month_bounds[1],))]
            for item in results:
                item["asset_url"] = f"/api/v1/result-versions/{item['version_id']}/asset"

            # The timeline and chart count actual stored events, not task edits
            # or generated previews. A refinement is one result event but the
            # result-task KPI still counts its task only once per period.
            event_source = f"""
                    SELECT 'result' AS kind,v.created_at,t.name AS label,t.task_id
                    {RESULT_FROM}
                    UNION ALL
                    SELECT 'image',i.archived_at,'灵感图片',NULL {IMAGE_FROM}
                    UNION ALL
                    SELECT 'material',r.created_at,
                        COALESCE(NULLIF(TRIM(r.label),''),'局部素材'),NULL {MATERIAL_FROM}
                """
            activity_start = min(month_bounds[0], week_bounds[0])
            events = [dict(row) for row in conn.execute(f"""
                SELECT kind,created_at,label,task_id FROM ({event_source})
                WHERE julianday(created_at) >= julianday(?)
                    AND julianday(created_at) < julianday(?)
                ORDER BY julianday(created_at) DESC,kind DESC
                """, (activity_start, month_bounds[1]))]
            recent_events = [dict(row) for row in conn.execute(f"""
                SELECT kind,created_at,label,task_id FROM ({event_source})
                WHERE julianday(created_at) < julianday(?)
                ORDER BY julianday(created_at) DESC,kind DESC LIMIT 3
                """, (month_bounds[1],))]
            days = [(week_start + timedelta(days=i)).isoformat() for i in range(7)]
            daily = {day: 0 for day in days}
            for event in events:
                day = _local_date(event["created_at"], tz, device_local)
                if day in daily:
                    daily[day] += 1
            week_activity = [{"date": day, "events": daily[day]} for day in days]

            continue_row = conn.execute("""SELECT task_id,name FROM design_task
                WHERE archived_at IS NULL ORDER BY julianday(updated_at) DESC,task_id DESC LIMIT 1""").fetchone()
            pending_images = conn.execute("""SELECT COUNT(*) FROM source_image
                WHERE deleted_at IS NULL AND archived_at IS NULL AND reviewed_at IS NULL""").fetchone()[0]

        return {
            "month": month_start.strftime("%Y-%m"),
            "week_start": week_start.isoformat(),
            "timezone_offset": now.strftime("%z"),
            "metrics": metrics,
            "recent_results": results,
            "week_activity": week_activity,
            "active_days": sum(day["events"] > 0 for day in week_activity),
            "recent_events": recent_events,
            "continue_task": dict(continue_row) if continue_row else None,
            "pending_images": pending_images,
        }
