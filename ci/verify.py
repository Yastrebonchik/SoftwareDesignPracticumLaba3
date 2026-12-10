#!/usr/bin/env python3
"""Run both Jenkins jobs and check their causes, artifact and live endpoint."""
import argparse
import base64
import http.cookiejar
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

base = "http://127.0.0.1:18080"
state = Path(__file__).resolve().parent / ".state/jenkins"
password = (state / "admin").read_text().strip()
auth = base64.b64encode(("lab-admin:" + password).encode()).decode()
client = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(path, data=None, headers=None):
    req = Request(base + path, data=data, headers={"Authorization": "Basic " + auth, **(headers or {})})
    return client.open(req, timeout=60)


def api(path):
    with call(path + "/api/json") as response:
        return json.load(response)


def eventually(check, minutes=45):
    end = time.monotonic() + minutes * 60
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(6)
    raise TimeoutError("Timed out waiting for Jenkins")


with call("/crumbIssuer/api/json") as response:
    crumb = json.load(response)
headers = {crumb["crumbRequestField"]: crumb["crumb"]}


def enqueue(job, params=None):
    path = "/job/" + job + ("/buildWithParameters" if params else "/build")
    with call(path, urlencode(params or {}).encode(), headers) as response:
        queue = urlsplit(response.headers["Location"]).path.rstrip("/")
    def executable():
        item = api(queue)
        if item.get("cancelled"):
            raise RuntimeError("Queue item cancelled: " + queue)
        return item.get("executable", {}).get("number")
    return eventually(executable)


def finish(job, number):
    path = f"/job/{job}/{number}"
    print("Waiting for", path, flush=True)
    def completed():
        info = api(path)
        return info if info.get("result") and not info.get("building") else None
    run = eventually(completed)
    if run["result"] != "SUCCESS":
        raise RuntimeError(f"{path} ended with {run['result']}. See {base}{path}/console")
    return run


def causes(run):
    return [c for a in run["actions"] for c in a.get("causes", [])]


def health():
    with urlopen("http://127.0.0.1:18083/health", timeout=15) as response:
        status = json.load(response)["status"]
    if status != "UP":
        raise RuntimeError("Application health: " + status)
    return status


def installed_checksum():
    return subprocess.check_output(["sudo", "sha256sum", "/opt/notes/app.jar"], text=True).split()[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=int, help="Verify an existing notes-build run and repeat its deployment")
    build = parser.parse_args().build or enqueue("notes-build")
    result = finish("notes-build", build)
    release = result["description"]
    if not re.fullmatch(fr"{build}-[0-9a-f]{{40}}", release):
        raise RuntimeError("Unexpected release " + str(release))
    def downstream():
        for record in api("/job/notes-deploy")["builds"][:15]:
            candidate = api("/job/notes-deploy/" + str(record["number"]))
            if any(c.get("upstreamProject") == "notes-build" and c["upstreamBuild"] == build
                   for c in causes(candidate)):
                return record["number"]
        return None
    auto = eventually(downstream)
    first = finish("notes-deploy", auto)
    if first["description"] != release:
        raise RuntimeError("Automatic deployment selected a different release")
    checksum = installed_checksum()
    nx_auth = base64.b64encode(("notes-ci:" + (state / "nexus").read_text().strip()).encode()).decode()
    url = f"http://127.0.0.1:18081/repository/notes-releases/{release}/app.jar.sha256"
    with urlopen(Request(url, headers={"Authorization": "Basic " + nx_auth}), timeout=20) as response:
        published_checksum = response.read().decode().split()[0]
    if checksum != published_checksum:
        raise RuntimeError("Installed JAR differs from the Nexus release")
    tests = api(f"/job/notes-build/{build}/testReport")
    if not tests["passCount"] or tests["failCount"] or tests["skipCount"]:
        raise RuntimeError("Expected passing tests from Jenkins")
    with call(f"/job/notes-build/{build}/artifact/app/target/allure-report/index.html") as response:
        if b"allure" not in response.read(65536).lower():
            raise RuntimeError("Allure HTML report missing")
    print(f"JUnit: {tests['passCount']} passed; Allure report archived", flush=True)
    print(f"Build #{build}, automatic deploy #{auto}, release {release}, health {health()}", flush=True)
    manual = enqueue("notes-deploy", {"RELEASE": release})
    second = finish("notes-deploy", manual)
    if not any(c.get("userId") == "lab-admin" for c in causes(second)):
        raise RuntimeError("Missing manual build cause")
    if second["description"] != release or installed_checksum() != checksum:
        raise RuntimeError("Manual deployment changed the installed release")
    print(f"Manual deploy #{manual}, same release, SHA-256 {checksum}, health {health()}", flush=True)
