# SupplySense Keycloak image: Keycloak 26 plus the SupplySense realm definition.
# The realm file is copied into the image so every machine gets the identical setup,
# and Keycloak imports it on startup (--import-realm). An existing realm is never overwritten.
FROM quay.io/keycloak/keycloak:26.0

# Create the import folder first with normal folder permissions (755: Keycloak can enter it),
# then copy the realm file in as readable (644). Keycloak runs as a non-root user, so both matter.
RUN mkdir -p /opt/keycloak/data/import
COPY --chmod=644 realm/supplysense-realm.json /opt/keycloak/data/import/supplysense-realm.json
