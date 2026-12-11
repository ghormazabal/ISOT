"""Templates de render que trae la herramienta (`templates/manifests/`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from isot.renders import ContextBuilder, find_template, render_template
from isot.rules.context import load_context

from tests.conftest import seed_mini_repo, write_yaml

MODEL = {
    "version": 1,
    "site": "site-a",
    "cluster": "k8s-prod",
    "status": "active",
    "phases": [
        {"id": "bootstrap"},
        {"id": "day-1", "depends_on": ["bootstrap"]},
        {"id": "cutover", "depends_on": ["day-1"]},
    ],
    "inputs": [
        {"id": "versiones", "kind": "file-txt", "path": "deployments/inputs/versions.txt", "precedence": 10},
        {"id": "tag", "kind": "ci-var", "name": "IMAGE_TAG", "precedence": 20},
    ],
    "components": [
        {
            "id": "base",
            "tool": "ansible",
            "phase": "bootstrap",
            "owner": "ansible",
            "hosts": ["server-01"],
            "groups": ["workers"],
            "description": "Distro y red del nodo.",
        },
        {
            "id": "cluster",
            "tool": "helm",
            "phase": "day-1",
            "owner": "managedchart",
            "release": "cluster",
            "version": "1.0.0",
            "depends_on": ["base"],
        },
        {
            "id": "overlay",
            "tool": "gitops",
            "phase": "cutover",
            "owner": "gitops",
            "version": "2.1.0",
            "namespace": "overlay",
            "source": "clusters/k8s-prod/overlay",
            "depends_on": ["cluster"],
        },
    ],
}


@pytest.fixture
def data_repo(tmp_path: Path) -> Path:
    root = seed_mini_repo(tmp_path)
    write_yaml(root / "deployments" / "k8s-prod.yaml", MODEL)
    (root / "deployments" / "inputs").mkdir(parents=True, exist_ok=True)
    (root / "deployments" / "inputs" / "versions.txt").write_text("cluster=1.0.0\n", encoding="utf-8")
    return root


def render(root: Path, template_id: str, **kwargs: Any) -> dict[str, str]:
    result = render_template(
        find_template(root, template_id),
        ContextBuilder(load_context(root)),
        site=kwargs.pop("site", "site-a"),
        cluster=kwargs.pop("cluster", "k8s-prod"),
        params=kwargs.pop("params", None),
        instance_id="t",
    )
    assert result.errors == [], result.errors
    return {item["path"]: item["content"] for item in result.files}


def docs(text: str) -> list[dict[str, Any]]:
    return [item for item in yaml.safe_load_all(text) if isinstance(item, dict)]


def test_helm_values_effective(data_repo: Path) -> None:
    files = render(data_repo, "helm-values-effective")
    assert set(files) == {"values/cluster.yaml", "values-strategy.md"}
    values = yaml.safe_load(files["values/cluster.yaml"])
    # k8s-prod declara values_inline sobre el chart «cluster» (merge por defecto).
    assert values["cluster"] == {"name": "k8s-prod"}
    assert values["cniConfig"]["mtu"] == 1440
    assert "estrategia: merge" in files["values/cluster.yaml"]
    assert "| `cluster` |" in files["values-strategy.md"]
    assert "1.0.0" in files["values-strategy.md"]


def test_fleet_managedchart(data_repo: Path) -> None:
    files = render(data_repo, "fleet-managedchart")
    chart = yaml.safe_load(files["cluster.yaml"])
    assert chart["kind"] == "ManagedChart"
    assert chart["metadata"]["name"] == "k8s-prod-cluster"
    assert (chart["spec"]["version"], chart["spec"]["releaseName"]) == ("1.0.0", "cluster")
    assert chart["spec"]["targets"][0]["clusterSelector"]["matchLabels"] == {"isot.local/cluster": "k8s-prod"}
    assert chart["spec"]["values"]["cluster"] == {"name": "k8s-prod"}
    assert [item["metadata"]["name"] for item in docs(files["managedcharts.yaml"])] == ["k8s-prod-cluster"]


def test_fleet_managedchart_sin_values_inline(data_repo: Path) -> None:
    files = render(data_repo, "fleet-managedchart", params={"inline_values": False})
    assert "values" not in yaml.safe_load(files["cluster.yaml"])["spec"]


def test_gitops_bundle(data_repo: Path) -> None:
    files = render(data_repo, "gitops-bundle", params={"repo_url": "https://git.example.invalid/datos.git"})
    app = yaml.safe_load(files["overlay.yaml"])
    assert (app["kind"], app["metadata"]["name"]) == ("Application", "k8s-prod-overlay")
    assert app["metadata"]["labels"]["isot.local/phase"] == "cutover"
    assert app["metadata"]["annotations"]["isot.local/depends-on"] == "cluster"
    assert app["spec"]["source"]["targetRevision"] == "2.1.0"
    assert app["spec"]["source"]["path"] == "clusters/k8s-prod/overlay"
    assert app["spec"]["destination"]["namespace"] == "overlay"
    # Solo los componentes tool: gitops.
    assert [item["metadata"]["name"] for item in docs(files["applications.yaml"])] == ["k8s-prod-overlay"]


def test_gitops_bundle_sin_modelo_de_despliegue(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    files = render(root, "gitops-bundle")
    assert docs(files["applications.yaml"]) == []
    assert "no declara deployments/" in files["applications.yaml"]


def test_ansible_inventory(data_repo: Path) -> None:
    files = render(data_repo, "ansible-inventory", cluster=None, params={"ansible_user": "operador"})
    inventory = yaml.safe_load(files["inventory.yaml"])
    children = inventory["all"]["children"]
    assert set(children["baremetal"]["hosts"]) == {"server-01"}
    assert children["vms"]["hosts"] == {}
    assert children["baremetal"]["hosts"]["server-01"]["ansible_host"] == "10.0.1.15"
    assert children["cluster_k8s_prod"]["hosts"] == {"server-01": None}
    assert children["role_k8s_worker"]["hosts"] == {"server-01": None}
    # Grupo que cita el componente ansible de deployments/.
    assert children["workers"]["hosts"] == {"server-01": None}
    # Los switches no son hosts de Ansible.
    assert "switch-core" not in str(inventory)
    group_all = yaml.safe_load(files["group_vars/all.yaml"])
    assert (group_all["isot_site"], group_all["ansible_user"]) == ("site-a", "operador")
    baremetal = yaml.safe_load(files["group_vars/baremetal.yaml"])
    assert (baremetal["isot_host_type"], baremetal["isot_baremetal_count"]) == ("baremetal", 1)
    assert yaml.safe_load(files["group_vars/vms.yaml"])["isot_vm_count"] == 0


def test_containerd_registries(data_repo: Path) -> None:
    files = render(
        data_repo,
        "containerd-registries",
        params={
            "mirrors": {"docker.io": ["https://registry.example.invalid"]},
            "ca_files": {"registry.example.invalid": "/etc/ssl/certs/lab.crt"},
        },
    )
    data = yaml.safe_load(files["registries.yaml"])
    assert data["mirrors"]["docker.io"]["endpoint"] == ["https://registry.example.invalid"]
    assert data["configs"]["registry.example.invalid"]["tls"]["ca_file"] == "/etc/ssl/certs/lab.crt"
    assert "credenciales" in files["registries.yaml"]
    assert "auth" not in data


def test_containerd_registries_sin_mirrors(data_repo: Path) -> None:
    files = render(data_repo, "containerd-registries")
    assert yaml.safe_load(files["registries.yaml"])["mirrors"] == {}
    assert "nada que configurar" in files["registries.yaml"]


def test_storage_class(data_repo: Path) -> None:
    files = render(
        data_repo,
        "storage-class",
        params={
            "classes": [
                {
                    "name": "rapido",
                    "provisioner": "csi.example.invalid",
                    "default": True,
                    "parameters": {"fsType": "ext4"},
                },
                {"name": "lento", "reclaim_policy": "Retain", "volume_binding_mode": "WaitForFirstConsumer"},
            ]
        },
    )
    rapido = yaml.safe_load(files["rapido.yaml"])
    assert rapido["kind"] == "StorageClass"
    assert rapido["metadata"]["annotations"]["storageclass.kubernetes.io/is-default-class"] == "true"
    assert rapido["parameters"] == {"fsType": "ext4"}
    lento = next(item for item in docs(files["storage-classes.yaml"]) if item["metadata"]["name"] == "lento")
    assert (lento["reclaimPolicy"], lento["volumeBindingMode"]) == ("Retain", "WaitForFirstConsumer")
    assert lento["provisioner"] == "kubernetes.io/no-provisioner"


def test_storage_class_sin_clases(data_repo: Path) -> None:
    files = render(data_repo, "storage-class")
    assert set(files) == {"storage-classes.yaml"}
    assert "params.classes está vacío" in files["storage-classes.yaml"]


def test_node_config(data_repo: Path) -> None:
    files = render(
        data_repo,
        "node-config",
        params={
            "batches": [
                {
                    "name": "canario",
                    "status": "canary",
                    "hosts": ["server-01", "no-esta"],
                    "sysctls": {"net.ipv4.tcp_fin_timeout": 30},
                    "kernel_args": ["intel_iommu=on"],
                },
                {"name": "resto", "selector": {"isot.local/batch": "resto"}},
            ]
        },
    )
    canario = yaml.safe_load(files["canario.yaml"])
    assert canario["metadata"]["labels"]["isot.local/status"] == "canary"
    assert [item["name"] for item in canario["spec"]["nodes"]] == ["no-esta", "server-01"]
    assert canario["spec"]["sysctls"] == {"net.ipv4.tcp_fin_timeout": "30"}
    assert canario["spec"]["kernelArgs"] == ["intel_iommu=on"]
    # El host que no es miembro del clúster queda señalado en un comentario.
    assert "no-esta no es miembro" in files["canario.yaml"]
    resto = yaml.safe_load(files["resto.yaml"])
    assert resto["spec"]["nodeSelector"] == {"isot.local/batch": "resto"}


def test_apply_checklist(data_repo: Path) -> None:
    files = render(data_repo, "apply-checklist", cluster=None)
    text = files["apply-checklist.md"]
    assert "## Modelo `k8s-prod` — clúster `k8s-prod`" in text
    assert "### 1. Fase `bootstrap`" in text
    assert "### 2. Fase `day-1`" in text
    assert "### 3. Fase `cutover`" in text
    assert text.index("`base`") < text.index("`cluster`") < text.index("`overlay`")
    assert "managedchart" in text
    assert "| 1 | `versiones` | file-txt | deployments/inputs/versions.txt |" in text
    assert "GENERATED BY ISoT" not in text  # markdown: sin cabecera inyectada


def test_apply_checklist_sin_modelo(tmp_path: Path) -> None:
    root = seed_mini_repo(tmp_path)
    text = render(root, "apply-checklist", cluster=None)["apply-checklist.md"]
    assert "no declara `deployments/" in text


def test_apply_checklist_muestra_los_ciclos(data_repo: Path) -> None:
    model = {
        **MODEL,
        "components": [
            {"id": "a", "tool": "kubectl", "phase": "day-1", "depends_on": ["b"]},
            {"id": "b", "tool": "kubectl", "phase": "day-1", "depends_on": ["a"]},
        ],
    }
    write_yaml(data_repo / "deployments" / "k8s-prod.yaml", model)
    text = render(data_repo, "apply-checklist", cluster=None)["apply-checklist.md"]
    assert "ciclos de dependencias" in text
    assert "DEP-002" in text


def test_metallb_pools_bgp(data_repo: Path) -> None:
    path = data_repo / "sites" / "site-a" / "clusters" / "k8s-prod.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["metallb"]["mode"] = "BGP"
    write_yaml(path, data)
    files = render(data_repo, "metallb-pools", params={"bgp_aggregation_length": 32, "bgp_local_pref": 100})
    kinds = [item["kind"] for item in docs(files["metallb-pools.yaml"])]
    assert kinds == ["IPAddressPool", "BGPAdvertisement"]
    advert = docs(files["metallb-pools.yaml"])[1]
    assert (advert["spec"]["aggregationLength"], advert["spec"]["localPref"]) == (32, 100)


def test_metallb_pools_l2_sigue_igual(data_repo: Path) -> None:
    files = render(data_repo, "metallb-pools")
    assert [item["kind"] for item in docs(files["metallb-pools.yaml"])] == [
        "IPAddressPool",
        "L2Advertisement",
    ]
