# Catálogo de charts (ficticio)

- platform 1.2.0 y metallb 0.14.9, values_strategy merge.
- apps 1.4.2 se reemplaza entero (values_strategy replace) y repite image, customValues y persistence.
  persistence sigue enabled con helm.sh/resource-policy keep.
  El override deja customValues.replicas en 1.
- gateway 2.1.0 reemplaza solo el bloque customValues y repite ingress, hosts y replicas.
- edge 0.9.1. La plantilla edge-hosted queda en status template porque el clúster edge2-edge la usa.
- retired-notes 0.1.0 está deprecated y nadie la referencia.
- Registries: docker.io y registry.example.invalid apuntan a https://registry.example.invalid. Sin credenciales.
