"""
MCP Server for Analytics & Reporting
Connects to Google Analytics (GA4) and Mixpanel for unified analytics access.
"""

import json
import os
import base64
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, Any
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, Field, ConfigDict
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
server = FastMCP("analytics_mcp")


# ============================================================================
# Enums and Models
# ============================================================================

class ResponseFormat(str, Enum):
    """Output format for read operations."""
    MARKDOWN = "markdown"
    JSON = "json"


class DateRange(BaseModel):
    """Date range for analytics queries."""
    model_config = ConfigDict(str_strip_whitespace=True)

    start_date: str = Field(description="Start date in YYYY-MM-DD format")
    end_date: str = Field(description="End date in YYYY-MM-DD format")


class GA4Report(BaseModel):
    """GA4 report result."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    dimensions: list[str] = Field(description="Dimension names")
    metrics: list[str] = Field(description="Metric names")
    rows: list[dict[str, Any]] = Field(description="Report rows")
    row_count: int = Field(description="Total number of rows")


class MixpanelData(BaseModel):
    """Mixpanel data result."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    status: str = Field(description="Query status")
    data: dict[str, Any] = Field(description="Query result data")
    timestamp: str = Field(description="Query timestamp")


# ============================================================================
# Utility Functions
# ============================================================================

def _get_env(var_name: str, required: bool = True) -> Optional[str]:
    """Get environment variable with error handling."""
    value = os.getenv(var_name)
    if required and not value:
        raise ValueError(f"Environment variable '{var_name}' is required but not set")
    return value


async def _api_request(
    method: str,
    url: str,
    headers: Optional[dict] = None,
    json_data: Optional[dict] = None,
    params: Optional[dict] = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Make async HTTP request with error handling."""
    headers = headers or {}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(
                method,
                url,
                headers=headers,
                json=json_data,
                params=params,
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as e:
        raise RuntimeError(f"API request failed: {e.status_code} - {e.response.text}")
    except Exception as e:
        raise RuntimeError(f"API request error: {str(e)}")


def _handle_error(error: Exception, context: str) -> str:
    """Format error message for response."""
    return f"Error in {context}: {str(error)}"


def _format_ts(ts: Optional[float] = None) -> str:
    """Format timestamp as ISO 8601."""
    if ts is None:
        ts = datetime.now().timestamp()
    return datetime.fromtimestamp(ts).isoformat()


def _truncate(text: str, max_length: int = 100) -> str:
    """Truncate text to max length."""
    if len(text) > max_length:
        return text[:max_length - 3] + "..."
    return text


def _get_ga4_headers(access_token: str) -> dict:
    """Get headers for GA4 API requests."""
    return {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }


def _get_mixpanel_auth(project_secret: str) -> str:
    """Get Mixpanel Authorization header value."""
    credentials = base64.b64encode(f"{project_secret}:".encode()).decode()
    return f"Basic {credentials}"


def _parse_ga4_response(response: dict) -> GA4Report:
    """Parse GA4 API response into GA4Report."""
    dimensions = []
    metrics = []
    rows = []

    if "dimensionHeaders" in response:
        dimensions = [h["name"] for h in response["dimensionHeaders"]]

    if "metricHeaders" in response:
        metrics = [h["name"] for h in response["metricHeaders"]]

    if "rows" in response:
        for row in response["rows"]:
            row_dict = {}
            if "dimensions" in row:
                for i, dim_val in enumerate(row["dimensions"]):
                    if i < len(dimensions):
                        row_dict[dimensions[i]] = dim_val
            if "metricValues" in row:
                for i, metric_val in enumerate(row["metricValues"]):
                    if i < len(metrics):
                        row_dict[metrics[i]] = metric_val.get("value", "0")
            rows.append(row_dict)

    return GA4Report(
        dimensions=dimensions,
        metrics=metrics,
        rows=rows,
        row_count=len(rows),
    )


# ============================================================================
# Google Analytics GA4 Tools
# ============================================================================

@server.tool(
    description="Run a custom report on GA4 data with specified dimensions and metrics",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def ga4_run_report(
    property_id: str = Field(description="GA4 property ID"),
    dimensions: list[str] = Field(description="List of dimension names (e.g., 'pagePath', 'deviceCategory')"),
    metrics: list[str] = Field(description="List of metric names (e.g., 'activeUsers', 'screenPageViews')"),
    start_date: str = Field(description="Start date in YYYY-MM-DD format"),
    end_date: str = Field(description="End date in YYYY-MM-DD format"),
    limit: int = Field(default=10, ge=1, le=100000, description="Max rows to return"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Run a custom GA4 report with dimensions, metrics, and date range."""
    try:
        access_token = _get_env("GA4_ACCESS_TOKEN")

        payload = {
            "dateRanges": [
                {
                    "startDate": start_date,
                    "endDate": end_date,
                }
            ],
            "dimensions": [{"name": d} for d in dimensions],
            "metrics": [{"name": m} for m in metrics],
            "limit": limit,
        }

        url = f"https://analyticsreporting.googleapis.com/v4/properties/{property_id}:runReport"
        headers = _get_ga4_headers(access_token)

        response = await _api_request("POST", url, headers=headers, json_data=payload)
        report = _parse_ga4_response(response)

        if response_format == ResponseFormat.JSON:
            return json.dumps(report.model_dump(), indent=2)
        else:
            md = f"# GA4 Report: {property_id}\n\n"
            md += f"**Date Range:** {start_date} to {end_date}\n"
            md += f"**Dimensions:** {', '.join(dimensions)}\n"
            md += f"**Metrics:** {', '.join(metrics)}\n"
            md += f"**Total Rows:** {report.row_count}\n\n"
            md += "## Data\n\n"
            if report.rows:
                md += "| " + " | ".join(report.dimensions + report.metrics) + " |\n"
                md += "| " + " | ".join(["---"] * len(report.dimensions + report.metrics)) + " |\n"
                for row in report.rows[:100]:
                    values = [str(row.get(col, "")) for col in report.dimensions + report.metrics]
                    md += "| " + " | ".join(values) + " |\n"
            return md

    except Exception as e:
        return _handle_error(e, "ga4_run_report")


@server.tool(
    description="Get real-time active users from GA4",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def ga4_get_realtime(
    property_id: str = Field(description="GA4 property ID"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get real-time active users count from GA4."""
    try:
        access_token = _get_env("GA4_ACCESS_TOKEN")

        url = f"https://analyticsreporting.googleapis.com/v4/properties/{property_id}:runRealtimeReport"
        headers = _get_ga4_headers(access_token)

        payload = {
            "metrics": [{"name": "activeUsers"}],
        }

        response = await _api_request("POST", url, headers=headers, json_data=payload)

        active_users = 0
        if "totals" in response and response["totals"]:
            metric_vals = response["totals"][0].get("metricValues", [])
            if metric_vals:
                active_users = int(metric_vals[0].get("value", 0))

        if response_format == ResponseFormat.JSON:
            return json.dumps({
                "property_id": property_id,
                "active_users": active_users,
                "timestamp": _format_ts(),
            }, indent=2)
        else:
            return f"# Real-time Analytics\n\n**Property:** {property_id}\n**Active Users:** {active_users}\n**Timestamp:** {_format_ts()}"

    except Exception as e:
        return _handle_error(e, "ga4_get_realtime")


@server.tool(
    description="Get top pages by pageviews from GA4",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def ga4_get_top_pages(
    property_id: str = Field(description="GA4 property ID"),
    days: int = Field(default=7, ge=1, le=365, description="Number of days to look back"),
    limit: int = Field(default=10, ge=1, le=100, description="Number of pages to return"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get top pages by pageviews from GA4."""
    try:
        access_token = _get_env("GA4_ACCESS_TOKEN")

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days)

        payload = {
            "dateRanges": [
                {
                    "startDate": start_date.strftime("%Y-%m-%d"),
                    "endDate": end_date.strftime("%Y-%m-%d"),
                }
            ],
            "dimensions": [{"name": "pagePath"}],
            "metrics": [
                {"name": "screenPageViews"},
                {"name": "engagementRate"},
                {"name": "averageSessionDuration"},
            ],
            "limit": limit,
            "orderBys": [
                {
                    "metric": {"metricName": "screenPageViews"},
                    "desc": True,
                }
            ],
        }

        url = f"https://analyticsreporting.googleapis.com/v4/properties/{property_id}:runReport"
        headers = _get_ga4_headers(access_token)

        response = await _api_request("POST", url, headers=headers, json_data=payload)
        report = _parse_ga4_response(response)

        if response_format == ResponseFormat.JSON:
            return json.dumps(report.model_dump(), indent=2)
        else:
            md = f"# Top Pages (Last {days} days)\n\n"
            md += "| Page Path | Pageviews | Engagement Rate | Avg Duration |\n"
            md += "| --- | --- | --- | --- |\n"
            for row in report.rows:
                path = _truncate(row.get("pagePath", ""), 50)
                views = row.get("screenPageViews", "0")
                engagement = row.get("engagementRate", "0")
                duration = row.get("averageSessionDuration", "0")
                md += f"| {path} | {views} | {engagement} | {duration} |\n"
            return md

    except Exception as e:
        return _handle_error(e, "ga4_get_top_pages")


@server.tool(
    description="Get traffic source breakdown from GA4",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def ga4_get_traffic_sources(
    property_id: str = Field(description="GA4 property ID"),
    days: int = Field(default=7, ge=1, le=365, description="Number of days to look back"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get traffic source breakdown from GA4."""
    try:
        access_token = _get_env("GA4_ACCESS_TOKEN")

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days)

        payload = {
            "dateRanges": [
                {
                    "startDate": start_date.strftime("%Y-%m-%d"),
                    "endDate": end_date.strftime("%Y-%m-%d"),
                }
            ],
            "dimensions": [
                {"name": "sessionSource"},
                {"name": "sessionMedium"},
            ],
            "metrics": [
                {"name": "sessions"},
                {"name": "activeUsers"},
                {"name": "conversions"},
            ],
            "orderBys": [
                {
                    "metric": {"metricName": "sessions"},
                    "desc": True,
                }
            ],
            "limit": 25,
        }

        url = f"https://analyticsreporting.googleapis.com/v4/properties/{property_id}:runReport"
        headers = _get_ga4_headers(access_token)

        response = await _api_request("POST", url, headers=headers, json_data=payload)
        report = _parse_ga4_response(response)

        if response_format == ResponseFormat.JSON:
            return json.dumps(report.model_dump(), indent=2)
        else:
            md = f"# Traffic Sources (Last {days} days)\n\n"
            md += "| Source | Medium | Sessions | Active Users | Conversions |\n"
            md += "| --- | --- | --- | --- | --- |\n"
            for row in report.rows:
                source = row.get("sessionSource", "Unknown")
                medium = row.get("sessionMedium", "Unknown")
                sessions = row.get("sessions", "0")
                users = row.get("activeUsers", "0")
                conversions = row.get("conversions", "0")
                md += f"| {source} | {medium} | {sessions} | {users} | {conversions} |\n"
            return md

    except Exception as e:
        return _handle_error(e, "ga4_get_traffic_sources")


@server.tool(
    description="Get user and session metrics from GA4 for a date range",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def ga4_get_user_metrics(
    property_id: str = Field(description="GA4 property ID"),
    start_date: str = Field(description="Start date in YYYY-MM-DD format"),
    end_date: str = Field(description="End date in YYYY-MM-DD format"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get user and session metrics from GA4."""
    try:
        access_token = _get_env("GA4_ACCESS_TOKEN")

        payload = {
            "dateRanges": [
                {
                    "startDate": start_date,
                    "endDate": end_date,
                }
            ],
            "metrics": [
                {"name": "activeUsers"},
                {"name": "newUsers"},
                {"name": "sessions"},
                {"name": "bounceRate"},
                {"name": "averageSessionDuration"},
                {"name": "engagementRate"},
                {"name": "conversions"},
                {"name": "conversionRate"},
            ],
        }

        url = f"https://analyticsreporting.googleapis.com/v4/properties/{property_id}:runReport"
        headers = _get_ga4_headers(access_token)

        response = await _api_request("POST", url, headers=headers, json_data=payload)

        metrics_data = {}
        if "totals" in response and response["totals"]:
            metric_headers = response.get("metricHeaders", [])
            metric_values = response["totals"][0].get("metricValues", [])
            for i, header in enumerate(metric_headers):
                metric_name = header["name"]
                value = metric_values[i]["value"] if i < len(metric_values) else "0"
                metrics_data[metric_name] = value

        if response_format == ResponseFormat.JSON:
            return json.dumps({
                "property_id": property_id,
                "date_range": {
                    "start_date": start_date,
                    "end_date": end_date,
                },
                "metrics": metrics_data,
                "timestamp": _format_ts(),
            }, indent=2)
        else:
            md = f"# User & Session Metrics\n\n"
            md += f"**Property:** {property_id}\n"
            md += f"**Period:** {start_date} to {end_date}\n\n"
            md += "## Key Metrics\n\n"
            for metric, value in metrics_data.items():
                md += f"- **{metric}:** {value}\n"
            return md

    except Exception as e:
        return _handle_error(e, "ga4_get_user_metrics")


# ============================================================================
# Mixpanel Tools
# ============================================================================

@server.tool(
    description="Query Mixpanel event data",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def mixpanel_query_events(
    event_name: str = Field(description="Event name to query"),
    project_id: str = Field(description="Mixpanel project ID"),
    days: int = Field(default=7, ge=1, le=365, description="Number of days to look back"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Query Mixpanel event data."""
    try:
        project_secret = _get_env("MIXPANEL_SERVICE_SECRET")

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days)

        params = {
            "event": event_name,
            "unit": "day",
            "type": "unique",
            "from_date": start_date.strftime("%Y-%m-%d"),
            "to_date": end_date.strftime("%Y-%m-%d"),
        }

        url = f"https://mixpanel.com/api/2.0/events/properties/top_event_names"
        headers = {
            "Authorization": _get_mixpanel_auth(project_secret),
            "Accept": "application/json",
        }

        response = await _api_request("GET", url, headers=headers, params=params)

        if response_format == ResponseFormat.JSON:
            return json.dumps({
                "event": event_name,
                "project_id": project_id,
                "period": f"{start_date} to {end_date}",
                "data": response,
                "timestamp": _format_ts(),
            }, indent=2)
        else:
            md = f"# Event Query: {event_name}\n\n"
            md += f"**Project:** {project_id}\n"
            md += f"**Period:** {start_date} to {end_date}\n\n"
            md += "## Results\n\n"
            md += f"```json\n{json.dumps(response, indent=2)}\n```\n"
            return md

    except Exception as e:
        return _handle_error(e, "mixpanel_query_events")


@server.tool(
    description="Get funnel conversion data from Mixpanel",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def mixpanel_get_funnels(
    funnel_id: str = Field(description="Funnel ID in Mixpanel"),
    project_id: str = Field(description="Mixpanel project ID"),
    days: int = Field(default=7, ge=1, le=365, description="Number of days to look back"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get funnel conversion data from Mixpanel."""
    try:
        project_secret = _get_env("MIXPANEL_SERVICE_SECRET")

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days)

        params = {
            "funnel_id": funnel_id,
            "unit": "day",
            "from_date": start_date.strftime("%Y-%m-%d"),
            "to_date": end_date.strftime("%Y-%m-%d"),
            "interval": 1,
        }

        url = "https://mixpanel.com/api/2.0/funnels"
        headers = {
            "Authorization": _get_mixpanel_auth(project_secret),
            "Accept": "application/json",
        }

        response = await _api_request("GET", url, headers=headers, params=params)

        if response_format == ResponseFormat.JSON:
            return json.dumps({
                "funnel_id": funnel_id,
                "project_id": project_id,
                "period": f"{start_date} to {end_date}",
                "data": response,
                "timestamp": _format_ts(),
            }, indent=2)
        else:
            md = f"# Funnel Analysis: {funnel_id}\n\n"
            md += f"**Project:** {project_id}\n"
            md += f"**Period:** {start_date} to {end_date}\n\n"
            md += "## Conversion Data\n\n"
            md += f"```json\n{json.dumps(response, indent=2)}\n```\n"
            return md

    except Exception as e:
        return _handle_error(e, "mixpanel_get_funnels")


@server.tool(
    description="Get retention/cohort analysis data from Mixpanel",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def mixpanel_get_retention(
    event_name: str = Field(description="Event to track for retention"),
    project_id: str = Field(description="Mixpanel project ID"),
    days: int = Field(default=30, ge=1, le=365, description="Number of days to analyze"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get retention/cohort analysis data from Mixpanel."""
    try:
        project_secret = _get_env("MIXPANEL_SERVICE_SECRET")

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days)

        params = {
            "event": event_name,
            "unit": "day",
            "from_date": start_date.strftime("%Y-%m-%d"),
            "to_date": end_date.strftime("%Y-%m-%d"),
        }

        url = "https://mixpanel.com/api/2.0/retention"
        headers = {
            "Authorization": _get_mixpanel_auth(project_secret),
            "Accept": "application/json",
        }

        response = await _api_request("GET", url, headers=headers, params=params)

        if response_format == ResponseFormat.JSON:
            return json.dumps({
                "event": event_name,
                "project_id": project_id,
                "period": f"{start_date} to {end_date}",
                "data": response,
                "timestamp": _format_ts(),
            }, indent=2)
        else:
            md = f"# Retention Analysis: {event_name}\n\n"
            md += f"**Project:** {project_id}\n"
            md += f"**Period:** {start_date} to {end_date}\n\n"
            md += "## Retention Data\n\n"
            md += f"```json\n{json.dumps(response, indent=2)}\n```\n"
            return md

    except Exception as e:
        return _handle_error(e, "mixpanel_get_retention")


@server.tool(
    description="Get top events by volume from Mixpanel",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def mixpanel_top_events(
    project_id: str = Field(description="Mixpanel project ID"),
    days: int = Field(default=7, ge=1, le=365, description="Number of days to look back"),
    limit: int = Field(default=20, ge=1, le=100, description="Number of events to return"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get top events by volume from Mixpanel."""
    try:
        project_secret = _get_env("MIXPANEL_SERVICE_SECRET")

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days)

        params = {
            "unit": "day",
            "type": "unique",
            "from_date": start_date.strftime("%Y-%m-%d"),
            "to_date": end_date.strftime("%Y-%m-%d"),
            "limit": limit,
        }

        url = "https://mixpanel.com/api/2.0/events/top"
        headers = {
            "Authorization": _get_mixpanel_auth(project_secret),
            "Accept": "application/json",
        }

        response = await _api_request("GET", url, headers=headers, params=params)

        if response_format == ResponseFormat.JSON:
            return json.dumps({
                "project_id": project_id,
                "period": f"{start_date} to {end_date}",
                "limit": limit,
                "data": response,
                "timestamp": _format_ts(),
            }, indent=2)
        else:
            md = f"# Top Events (Last {days} days)\n\n"
            md += f"**Project:** {project_id}\n"
            md += f"**Limit:** {limit} events\n\n"
            md += "## Events\n\n"
            if isinstance(response, dict) and "events" in response:
                for event in response["events"][:limit]:
                    md += f"- {event}\n"
            else:
                md += f"```json\n{json.dumps(response, indent=2)}\n```\n"
            return md

    except Exception as e:
        return _handle_error(e, "mixpanel_top_events")


@server.tool(
    description="Get user profile from Mixpanel by distinct_id",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def mixpanel_get_user_profile(
    distinct_id: str = Field(description="Mixpanel distinct_id or user ID"),
    project_id: str = Field(description="Mixpanel project ID"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get user profile from Mixpanel by distinct_id."""
    try:
        project_secret = _get_env("MIXPANEL_SERVICE_SECRET")

        params = {
            "distinct_id": distinct_id,
        }

        url = "https://mixpanel.com/api/2.0/engage"
        headers = {
            "Authorization": _get_mixpanel_auth(project_secret),
            "Accept": "application/json",
        }

        response = await _api_request("GET", url, headers=headers, params=params)

        if response_format == ResponseFormat.JSON:
            return json.dumps({
                "distinct_id": distinct_id,
                "project_id": project_id,
                "profile": response,
                "timestamp": _format_ts(),
            }, indent=2)
        else:
            md = f"# User Profile: {distinct_id}\n\n"
            md += f"**Project:** {project_id}\n\n"
            md += "## Profile Data\n\n"
            md += f"```json\n{json.dumps(response, indent=2)}\n```\n"
            return md

    except Exception as e:
        return _handle_error(e, "mixpanel_get_user_profile")


# ============================================================================
# Cross-Platform Tools
# ============================================================================

@server.tool(
    description="Get combined traffic overview from both GA4 and Mixpanel",
    hints={
        "readOnlyHint": True,
        "openWorldHint": True,
    }
)
async def analytics_traffic_overview(
    property_id: str = Field(description="GA4 property ID"),
    project_id: str = Field(description="Mixpanel project ID"),
    days: int = Field(default=7, ge=1, le=365, description="Number of days to look back"),
    response_format: ResponseFormat = Field(default=ResponseFormat.JSON, description="Output format"),
) -> str:
    """Get combined traffic overview from both GA4 and Mixpanel."""
    try:
        ga4_token = _get_env("GA4_ACCESS_TOKEN")
        mixpanel_secret = _get_env("MIXPANEL_SERVICE_SECRET")

        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days)

        # Get GA4 data
        ga4_payload = {
            "dateRanges": [
                {
                    "startDate": start_date.strftime("%Y-%m-%d"),
                    "endDate": end_date.strftime("%Y-%m-%d"),
                }
            ],
            "metrics": [
                {"name": "activeUsers"},
                {"name": "sessions"},
                {"name": "screenPageViews"},
                {"name": "bounceRate"},
                {"name": "conversions"},
            ],
        }

        ga4_url = f"https://analyticsreporting.googleapis.com/v4/properties/{property_id}:runReport"
        ga4_headers = _get_ga4_headers(ga4_token)
        ga4_response = await _api_request("POST", ga4_url, headers=ga4_headers, json_data=ga4_payload)

        ga4_data = {}
        if "totals" in ga4_response and ga4_response["totals"]:
            metric_headers = ga4_response.get("metricHeaders", [])
            metric_values = ga4_response["totals"][0].get("metricValues", [])
            for i, header in enumerate(metric_headers):
                metric_name = header["name"]
                value = metric_values[i]["value"] if i < len(metric_values) else "0"
                ga4_data[metric_name] = value

        # Get Mixpanel data
        mp_params = {
            "unit": "day",
            "type": "unique",
            "from_date": start_date.strftime("%Y-%m-%d"),
            "to_date": end_date.strftime("%Y-%m-%d"),
            "limit": 10,
        }

        mp_url = "https://mixpanel.com/api/2.0/events/top"
        mp_headers = {
            "Authorization": _get_mixpanel_auth(mixpanel_secret),
            "Accept": "application/json",
        }
        mp_response = await _api_request("GET", mp_url, headers=mp_headers, params=mp_params)

        overview = {
            "period": f"{start_date} to {end_date}",
            "ga4": {
                "property_id": property_id,
                "metrics": ga4_data,
            },
            "mixpanel": {
                "project_id": project_id,
                "top_events": mp_response,
            },
            "timestamp": _format_ts(),
        }

        if response_format == ResponseFormat.JSON:
            return json.dumps(overview, indent=2)
        else:
            md = f"# Traffic Overview\n\n**Period:** {start_date} to {end_date}\n\n"
            md += "## Google Analytics (GA4)\n\n"
            md += f"**Property ID:** {property_id}\n\n"
            for metric, value in ga4_data.items():
                md += f"- **{metric}:** {value}\n"
            md += "\n## Mixpanel\n\n"
            md += f"**Project ID:** {project_id}\n\n"
            if isinstance(mp_response, dict) and "events" in mp_response:
                md += "**Top Events:**\n\n"
                for event in mp_response["events"][:5]:
                    md += f"- {event}\n"
            return md

    except Exception as e:
        return _handle_error(e, "analytics_traffic_overview")


if __name__ == "__main__":
    server.run()
