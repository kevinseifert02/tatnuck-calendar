import base64
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_URL = "https://tatnuckcc.com/group/pages/clubcalendar"
OUTPUT_FILE = Path("public/Tatnuck_Club_Calendar.ics")
PORTLET = "_com_liferay_calendar_web_portlet_CalendarPortlet_INSTANCE_AFtX13D1fy9r_"


def load_auth_state():
    encoded = os.environ.get("TATNUCK_AUTH_JSON_BASE64")
    if not encoded:
        raise RuntimeError("Missing TATNUCK_AUTH_JSON_BASE64 GitHub secret.")
    state = base64.b64decode(encoded).decode("utf-8")
    json.loads(state)
    return json.loads(state)


def fetch_events():
    now = datetime.now()
    start = datetime(now.year, now.month, 1)
    end = datetime(now.year + 1, now.month, now.day)

    payload = {
        PORTLET + "calendarIds": "37314,55821,55827,5809666",
        PORTLET + "eventsPerPage": "-1",
        PORTLET + "statuses": "0,4,2,9,1",
        PORTLET + "startTimeDay": str(start.day),
        PORTLET + "startTimeHour": "0",
        PORTLET + "startTimeMinute": "0",
        PORTLET + "startTimeMonth": str(start.month - 1),
        PORTLET + "startTimeYear": str(start.year),
        PORTLET + "endTimeDay": str(end.day),
        PORTLET + "endTimeHour": "23",
        PORTLET + "endTimeMinute": "59",
        PORTLET + "endTimeMonth": str(end.month - 1),
        PORTLET + "endTimeYear": str(end.year),
        PORTLET + "viewName": "scheduler-month-view",
        PORTLET + "filterIds": "",
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state=load_auth_state())
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")

        events = page.evaluate("""async (payload) => {
            const url = new URL(location.href);
            url.searchParams.set('p_p_id',
                'com_liferay_calendar_web_portlet_CalendarPortlet_INSTANCE_AFtX13D1fy9r');
            url.searchParams.set('p_p_lifecycle', '2');
            url.searchParams.set('p_p_cacheability', 'cacheLevelPage');
            url.searchParams.set('doAsUserId', '');
            url.searchParams.set('p_p_resource_id', 'calendarBookings');

            const response = await fetch(url, {
                method: 'POST',
                credentials: 'include',
                headers: {
                    'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'
                },
                body: new URLSearchParams(payload)
            });

            if (!response.ok) {
                throw new Error('Tatnuck HTTP ' + response.status);
            }
            return await response.json();
        }""", payload)
        browser.close()

    if not isinstance(events, list):
        raise ValueError("Unexpected calendar response.")
    return events


def escape_ics(value):
    return (str(value or "")
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\n", "\\n")
            .replace("\r", ""))


def create_ics(events):
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Tatnuck Country Club//Calendar Sync//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Tatnuck Country Club",
    ]

    for event in events:
        event_id = event.get("calendarBookingId")
        if not event_id or not event.get("startTime") or not event.get("endTime"):
            continue

        lines.extend([
            "BEGIN:VEVENT",
            f"UID:tatnuck-{event_id}@tatnuckcc.com",
            f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
            f"SUMMARY:{escape_ics(event.get('title'))}",
        ])

        if event.get("description"):
            lines.append(f"DESCRIPTION:{escape_ics(event['description'])}")
        if event.get("location"):
            lines.append(f"LOCATION:{escape_ics(event['location'])}")

        start_ms = int(event["startTime"])
        end_ms = int(event["endTime"])

        if event.get("allDay"):
            start_date = datetime.fromtimestamp(start_ms / 1000, timezone.utc).strftime("%Y%m%d")
            end_date = (
                datetime.fromtimestamp(end_ms / 1000, timezone.utc).date()
                + timedelta(days=1)
            ).strftime("%Y%m%d")
            lines.append(f"DTSTART;VALUE=DATE:{start_date}")
            lines.append(f"DTEND;VALUE=DATE:{end_date}")
        else:
            start = datetime.fromtimestamp(start_ms / 1000, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            end = datetime.fromtimestamp(end_ms / 1000, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            lines.append(f"DTSTART:{start}")
            lines.append(f"DTEND:{end}")

        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    return sum(1 for line in lines if line == "BEGIN:VEVENT")


if __name__ == "__main__":
    print("Retrieving Tatnuck events...")
    events = fetch_events()
    count = create_ics(events)
    if count == 0:
        raise RuntimeError("No calendar events were written; refusing to publish an empty feed.")
    print(f"Retrieved {len(events)} records; wrote {count} calendar events.")
