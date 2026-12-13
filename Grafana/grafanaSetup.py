
import subprocess
import time
from pathlib import Path

import requests

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

GRAFANA_URL = "http://localhost:3000"
LOKI_URL = "http://localhost:3100"
PROMETHEUS_URL = "http://localhost:9090"

GRAFANA_USER = "admin"
GRAFANA_PASSWORD = "admin"

AUTH = (GRAFANA_USER, GRAFANA_PASSWORD)

PROJECT_DIR = Path(__file__).resolve().parent.parent
PROMETHEUS_CONFIG = PROJECT_DIR / "Prometheus" / "prometheus.yml"

NETWORK = "monitoring"

# --------------------------------------------------
# DOCKER HELPER
# --------------------------------------------------

def run_command(command):
    print("\nRunning:", " ".join(map(str, command)))

    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )

    if result.stdout:
        print(result.stdout)

    if result.returncode != 0:
        print(result.stderr)
        raise RuntimeError("Docker command failed.")

    return result


# --------------------------------------------------
# CHECK REQUIREMENTS
# --------------------------------------------------

def check_requirements():
    if not PROMETHEUS_CONFIG.exists():
        raise FileNotFoundError(
            f"Prometheus configuration not found: {PROMETHEUS_CONFIG}"
        )

    run_command(["docker", "--version"])
    print("\nDocker is ready.")
    print("Prometheus configuration found.")


# --------------------------------------------------
# CREATE DOCKER NETWORK
# --------------------------------------------------

def create_network():
    result = subprocess.run(
        ["docker", "network", "inspect", NETWORK],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        run_command(["docker", "network", "create", NETWORK])
    else:
        print("Monitoring network already exists.")


# --------------------------------------------------
# REMOVE OLD CONTAINERS
# --------------------------------------------------

def remove_old_containers():
    containers = [
        "prometheus",
        "grafana",
        "loki",
        "node-exporter"
    ]

    for container in containers:
        subprocess.run(
            ["docker", "rm", "-f", container],
            capture_output=True,
            text=True
        )

    print("Old monitoring containers cleaned up.")


# --------------------------------------------------
# START MONITORING CONTAINERS
# --------------------------------------------------

def start_containers():
    print("\nStarting Prometheus...")

    run_command([
        "docker", "run", "-d",
        "--name", "prometheus",
        "--network", NETWORK,
        "-p", "9090:9090",
        "--mount",
        f"type=bind,source={PROMETHEUS_CONFIG},"
        "target=/etc/prometheus/prometheus.yml,readonly",
        "prom/prometheus:latest"
    ])

    print("\nStarting Node Exporter...")

    run_command([
        "docker", "run", "-d",
        "--name", "node-exporter",
        "--network", NETWORK,
        "-p", "9100:9100",
        "prom/node-exporter:latest"
    ])

    print("\nStarting Loki...")

    run_command([
        "docker", "run", "-d",
        "--name", "loki",
        "--network", NETWORK,
        "-p", "3100:3100",
        "grafana/loki:2.9.8",
        "-config.file=/etc/loki/local-config.yaml"
    ])

    print("\nStarting Grafana...")

    run_command([
        "docker", "run", "-d",
        "--name", "grafana",
        "--network", NETWORK,
        "-p", "3000:3000",
        "-e", "GF_SECURITY_ADMIN_USER=admin",
        "-e", "GF_SECURITY_ADMIN_PASSWORD=admin",
        "grafana/grafana:latest"
    ])


# --------------------------------------------------
# WAIT FOR SERVICES
# --------------------------------------------------

def wait_for_service(url, service_name, auth=None):
    print(f"\nWaiting for {service_name}...")

    for attempt in range(40):
        try:
            response = requests.get(
                url,
                auth=auth,
                timeout=5
            )

            if response.status_code == 200:
                print(f"{service_name} is ready!")
                return

        except requests.RequestException:
            pass

        time.sleep(3)

    raise TimeoutError(
        f"{service_name} did not become ready in time."
    )


# --------------------------------------------------
# ADD GRAFANA DATA SOURCES
# --------------------------------------------------

def add_datasource(name, datasource_type, url, is_default=False):
    payload = {
        "name": name,
        "type": datasource_type,
        "url": url,
        "access": "proxy",
        "isDefault": is_default
    }

    response = requests.post(
        f"{GRAFANA_URL}/api/datasources",
        auth=AUTH,
        json=payload,
        timeout=15
    )

    if response.status_code == 409:
        print(f"{name} data source already exists.")
        existing = requests.get(
            f"{GRAFANA_URL}/api/datasources/name/{name}",
            auth=AUTH,
            timeout=15
        )
        existing.raise_for_status()
        return existing.json()["uid"]

    response.raise_for_status()

    print(f"{name} data source added successfully.")

    return response.json()["datasource"]["uid"]


# --------------------------------------------------
# SEND SAMPLE APPLICATION LOGS TO LOKI
# --------------------------------------------------

def send_sample_logs():
    timestamp = str(time.time_ns())

    payload = {
        "streams": [
            {
                "stream": {
                    "app": "myapp",
                    "job": "sample-app",
                    "level": "error"
                },
                "values": [
                    [
                        timestamp,
                        "ERROR: Sample application error for Grafana monitoring lab"
                    ]
                ]
            }
        ]
    }

    response = requests.post(
        f"{LOKI_URL}/loki/api/v1/push",
        json=payload,
        timeout=15
    )

    response.raise_for_status()

    print("Sample application error log sent to Loki.")


# --------------------------------------------------
# CREATE GRAFANA DASHBOARD
# --------------------------------------------------

def create_dashboard(prometheus_uid, loki_uid):

    dashboard = {
        "dashboard": {
            "id": None,
            "uid": "monitoring-lab",
            "title": "Monitoring Lab Dashboard",
            "tags": ["Grafana", "Prometheus", "Loki"],
            "timezone": "browser",
            "schemaVersion": 39,
            "version": 0,
            "refresh": "10s",
            "time": {
                "from": "now-15m",
                "to": "now"
            },
            "panels": [

                {
                    "id": 1,
                    "title": "CPU Usage",
                    "type": "timeseries",
                    "datasource": {
                        "type": "prometheus",
                        "uid": prometheus_uid
                    },
                    "targets": [
                        {
                            "expr": (
                                '100 * (1 - avg(rate('
                                'node_cpu_seconds_total{mode="idle"}'
                                '[5m])))'
                            ),
                            "legendFormat": "CPU Usage %",
                            "refId": "A"
                        }
                    ],
                    "gridPos": {
                        "x": 0, "y": 0, "w": 12, "h": 8
                    }
                },

                {
                    "id": 2,
                    "title": "Memory Usage",
                    "type": "timeseries",
                    "datasource": {
                        "type": "prometheus",
                        "uid": prometheus_uid
                    },
                    "targets": [
                        {
                            "expr": (
                                '100 * (1 - '
                                'node_memory_MemAvailable_bytes / '
                                'node_memory_MemTotal_bytes)'
                            ),
                            "legendFormat": "Memory Usage %",
                            "refId": "A"
                        }
                    ],
                    "gridPos": {
                        "x": 12, "y": 0, "w": 12, "h": 8
                    }
                },

                {
                    "id": 3,
                    "title": "Disk I/O",
                    "type": "timeseries",
                    "datasource": {
                        "type": "prometheus",
                        "uid": prometheus_uid
                    },
                    "targets": [
                        {
                            "expr": (
                                'rate(node_disk_read_bytes_total[5m]) + '
                                'rate(node_disk_written_bytes_total[5m])'
                            ),
                            "legendFormat": "Disk I/O bytes/sec",
                            "refId": "A"
                        }
                    ],
                    "gridPos": {
                        "x": 0, "y": 8, "w": 12, "h": 8
                    }
                },

                {
                    "id": 4,
                    "title": "Application Errors",
                    "type": "logs",
                    "datasource": {
                        "type": "loki",
                        "uid": loki_uid
                    },
                    "targets": [
                        {
                            "expr": '{app="myapp"} |= "ERROR"',
                            "refId": "A"
                        }
                    ],
                    "gridPos": {
                        "x": 12, "y": 8, "w": 12, "h": 8
                    }
                }
            ]
        },
        "overwrite": True
    }

    response = requests.post(
        f"{GRAFANA_URL}/api/dashboards/db",
        auth=AUTH,
        json=dashboard,
        timeout=20
    )

    response.raise_for_status()

    print("\nDashboard created successfully!")
    print("Dashboard URL:", GRAFANA_URL +
          "/d/monitoring-lab/monitoring-lab-dashboard")


# --------------------------------------------------
# MAIN EXECUTION
# --------------------------------------------------

def main():

    print("=" * 55)
    print("GRAFANA MONITORING AND TROUBLESHOOTING LAB")
    print("=" * 55)

    check_requirements()

    create_network()

    remove_old_containers()

    start_containers()

    wait_for_service(
        f"{GRAFANA_URL}/api/health",
        "Grafana",
        auth=AUTH
    )

    wait_for_service(
        f"{PROMETHEUS_URL}/-/ready",
        "Prometheus"
    )

    wait_for_service(
        f"{LOKI_URL}/ready",
        "Loki"
    )

    prometheus_uid = add_datasource(
        "Prometheus",
        "prometheus",
        "http://prometheus:9090",
        True
    )

    loki_uid = add_datasource(
        "Loki",
        "loki",
        "http://loki:3100"
    )

    send_sample_logs()

    create_dashboard(prometheus_uid, loki_uid)

    print("\n" + "=" * 55)
    print("GRAFANA MONITORING SETUP COMPLETED!")
    print("=" * 55)
    print("Grafana:     http://localhost:3000")
    print("Prometheus:  http://localhost:9090")
    print("Loki:        http://localhost:3100")
    print("Node Exporter: http://localhost:9100/metrics")
    print("Username: admin")
    print("Password: admin")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("\nSETUP FAILED:", error)
        raise
