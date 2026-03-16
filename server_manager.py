from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.request import urlopen, urlretrieve

from config import load_config
from utils import is_process_running, read_json, write_json


class ServerManager:
    def __init__(self) -> None:
        self.config = load_config()
        self.config.servers_dir.mkdir(parents=True, exist_ok=True)
        if not self.config.servers_json.exists():
            write_json(self.config.servers_json, {"servers": []})

    def _load(self) -> Dict[str, Any]:
        return read_json(self.config.servers_json, {"servers": []})

    def _save(self, data: Dict[str, Any]) -> None:
        write_json(self.config.servers_json, data)

    def _update_statuses(self, data: Dict[str, Any]) -> None:
        changed = False
        for server in data.get("servers", []):
            pid = int(server.get("pid") or 0)
            if server.get("status") == "running" and not is_process_running(pid):
                server["status"] = "stopped"
                server["pid"] = 0
                changed = True
        if changed:
            self._save(data)

    def list_servers(self) -> List[Dict[str, Any]]:
        data = self._load()
        self._update_statuses(data)
        return data.get("servers", [])

    def get_server(self, name: str) -> Optional[Dict[str, Any]]:
        data = self._load()
        self._update_statuses(data)
        for server in data.get("servers", []):
            if server.get("name") == name:
                return server
        return None

    def _next_name(self, data: Dict[str, Any]) -> str:
        existing = {s.get("name") for s in data.get("servers", [])}
        idx = 1
        while True:
            name = f"server_{idx}"
            if name not in existing:
                return name
            idx += 1

    def _next_port(self, data: Dict[str, Any]) -> int:
        used = {int(s.get("port", 0)) for s in data.get("servers", [])}
        port = 25565
        while port in used:
            port += 1
        return port

    def _download_paper(self, server_dir: Path) -> None:
        with urlopen("https://api.papermc.io/v2/projects/paper") as resp:
            info = json.loads(resp.read().decode("utf-8"))
        versions = info.get("versions", [])
        if not versions:
            raise RuntimeError("Paper versions not found")
        version = versions[-1]
        with urlopen(f"https://api.papermc.io/v2/projects/paper/versions/{version}") as resp:
            ver_info = json.loads(resp.read().decode("utf-8"))
        builds = ver_info.get("builds", [])
        if not builds:
            raise RuntimeError("Paper builds not found")
        build = builds[-1]
        jar_name = f"paper-{version}-{build}.jar"
        url = (
            "https://api.papermc.io/v2/projects/paper/versions/"
            f"{version}/builds/{build}/downloads/{jar_name}"
        )
        urlretrieve(url, server_dir / "server.jar")

    def _download_vanilla(self, server_dir: Path) -> None:
        with urlopen("https://launchermeta.mojang.com/mc/game/version_manifest.json") as resp:
            manifest = json.loads(resp.read().decode("utf-8"))
        latest = manifest.get("latest", {}).get("release")
        versions = {v["id"]: v["url"] for v in manifest.get("versions", [])}
        if not latest or latest not in versions:
            raise RuntimeError("Vanilla latest release not found")
        with urlopen(versions[latest]) as resp:
            version_info = json.loads(resp.read().decode("utf-8"))
        server_url = version_info.get("downloads", {}).get("server", {}).get("url")
        if not server_url:
            raise RuntimeError("Vanilla server url not found")
        urlretrieve(server_url, server_dir / "server.jar")

    def _build_spigot(self, server_dir: Path) -> None:
        buildtools = server_dir / "BuildTools.jar"
        urlretrieve(
            "https://hub.spigotmc.org/jenkins/job/BuildTools/lastSuccessfulBuild/artifact/target/BuildTools.jar",
            buildtools,
        )
        result = subprocess.run(
            ["java", "-jar", str(buildtools), "--rev", "latest"],
            cwd=server_dir,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(f"BuildTools failed: {result.stderr.strip()}")
        jars = sorted(server_dir.glob("spigot-*.jar"), key=lambda p: p.stat().st_mtime)
        if not jars:
            raise RuntimeError("Spigot jar not found after build")
        jars[-1].replace(server_dir / "server.jar")

    def _write_eula(self, server_dir: Path) -> None:
        (server_dir / "eula.txt").write_text("eula=true\n", encoding="utf-8")

    def _write_properties(self, server_dir: Path, port: int) -> None:
        props = [
            f"server-port={port}",
            "motd=Minecraft Server",
            "online-mode=true",
            "enable-query=false",
            "enable-rcon=false",
            "view-distance=10",
        ]
        (server_dir / "server.properties").write_text("\n".join(props) + "\n", encoding="utf-8")

    def create_server(self, server_type: str) -> Dict[str, Any]:
        data = self._load()
        self._update_statuses(data)
        if len(data.get("servers", [])) >= self.config.max_servers:
            raise RuntimeError("Server limit reached")

        name = self._next_name(data)
        port = self._next_port(data)
        server_dir = self.config.servers_dir / name
        server_dir.mkdir(parents=True, exist_ok=False)

        if server_type == "paper":
            self._download_paper(server_dir)
        elif server_type == "vanilla":
            self._download_vanilla(server_dir)
        elif server_type == "spigot":
            self._build_spigot(server_dir)
        else:
            raise RuntimeError("Unknown server type")

        self._write_eula(server_dir)
        self._write_properties(server_dir, port)

        server = {
            "name": name,
            "path": str(server_dir),
            "pid": 0,
            "status": "stopped",
            "port": port,
            "type": server_type,
        }
        data["servers"].append(server)
        self._save(data)

        self.start_server(name)
        return self.get_server(name) or server

    def start_server(self, name: str) -> Dict[str, Any]:
        data = self._load()
        self._update_statuses(data)
        for server in data.get("servers", []):
            if server.get("name") == name:
                if server.get("status") == "running":
                    return server
                server_dir = Path(server["path"])
                log_path = server_dir / "server_stdout.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log_file = open(log_path, "a", encoding="utf-8")
                process = subprocess.Popen(
                    [
                        "java",
                        f"-Xms{self.config.server_ram_min}",
                        f"-Xmx{self.config.server_ram_max}",
                        "-jar",
                        "server.jar",
                        "nogui",
                    ],
                    cwd=server_dir,
                    stdin=subprocess.DEVNULL,
                    stdout=log_file,
                    stderr=log_file,
                )
                server["pid"] = process.pid
                server["status"] = "running"
                self._save(data)
                return server
        raise RuntimeError("Server not found")

    def stop_server(self, name: str) -> Dict[str, Any]:
        data = self._load()
        self._update_statuses(data)
        for server in data.get("servers", []):
            if server.get("name") == name:
                pid = int(server.get("pid") or 0)
                if pid and is_process_running(pid):
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
                server["status"] = "stopped"
                server["pid"] = 0
                self._save(data)
                return server
        raise RuntimeError("Server not found")

    def restart_server(self, name: str) -> Dict[str, Any]:
        self.stop_server(name)
        time.sleep(1)
        return self.start_server(name)

    def delete_server(self, name: str) -> None:
        data = self._load()
        self._update_statuses(data)
        servers = data.get("servers", [])
        target = None
        for server in servers:
            if server.get("name") == name:
                target = server
                break
        if not target:
            raise RuntimeError("Server not found")
        self.stop_server(name)
        try:
            shutil.rmtree(Path(target["path"]), ignore_errors=True)
        except OSError:
            pass
        data["servers"] = [s for s in servers if s.get("name") != name]
        self._save(data)

    def get_logs(self, name: str) -> str:
        server = self.get_server(name)
        if not server:
            raise RuntimeError("Server not found")
        server_dir = Path(server["path"])
        log_path = server_dir / "logs" / "latest.log"
        if not log_path.exists():
            log_path = server_dir / "server_stdout.log"
        if not log_path.exists():
            return ""
        data = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(data[-20:])
