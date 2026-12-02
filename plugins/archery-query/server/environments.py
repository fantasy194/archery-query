"""Archery and Keycloak endpoints for each supported environment."""

ENVIRONMENTS = {
    "uat": {
        "site": "https://archery.derbysoft-test.com",
        "issuer": "https://keycloak.dbaws.net/realms/derbysoft-uat",
        "client_id": "archery",
    },
    "prod": {
        "site": "https://archery.dbaws.net",
        "issuer": "https://keycloak.dbaws.net/realms/derbysoft",
        "client_id": "archery",
    },
}
