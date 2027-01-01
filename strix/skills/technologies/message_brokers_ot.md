---
name: message_brokers_ot
description: "Security testing for message brokers, enterprise middleware consoles (ActiveMQ, RabbitMQ, Kafka, MQTT), and internet-exposed OT/ICS/building-control interfaces with strict read-only safety."
---

# Message Brokers, Middleware & Exposed OT/ICS Testing

Use this skill when recon or source analysis uncovers message brokers, enterprise middleware management consoles, or operational technology (OT/ICS, HVAC, refrigeration, building-management) interfaces.

## 1. Message Brokers & Middleware Consoles

1. **Apache ActiveMQ (`8161`, `61616`, `5672`, `61613`):**
   - Probe `http(s)://<host>:8161/admin/` and `/api/jolokia/version` for unauthenticated Jolokia/management access or default credentials (`admin:admin`).
   - Extract the exact ActiveMQ version from banners, Jolokia, or OpenWire (`61616`) handshakes and check for critical RCE/deserialization CVEs (e.g., `CVE-2023-46604`, `CVE-2026-34197`) via `web_search` / `nuclei`.
2. **RabbitMQ (`15672`, `5672`):**
   - Check `/api/overview`, `/api/whoami`, `/api/definitions` for unauthenticated access or default `guest:guest` credentials and exposed vhost/queue bindings or embedded credentials in definitions.
3. **Apache Kafka & Kafka Connect (`9092`, `8083`, `8081`):**
   - Check unauthenticated Kafka Connect REST (`:8083/connectors`, `/connectors/<name>/config` for leaked DB/cloud passwords) and Schema Registry (`:8081/subjects`) or unauthenticated broker topic listing.
4. **MQTT (`1883`, `8883`):**
   - Test read-only anonymous `CONNECT` and bounded `#` or `$SYS/#` subscription (1–2 seconds, max a few messages) to verify whether telemetry, device IDs, or commands are exposed without auth.

## 2. Internet-Exposed OT / ICS & Building-Control Surfaces

Internet-exposed refrigeration, HVAC, PLC, and SCADA controllers (e.g., Danfoss-class controllers, Niagara, Modbus/BACnet gateways) are high-impact targets:
- **Fingerprint ports & web portals:** `502` (Modbus TCP), `47808` (BACnet), `4840` (OPC-UA), `1911`/`4911` (Niagara Fox), and vendor HTTP/HTTPS control panels.
- **Passive & read-only verification only:**
  - Identify vendor, model, firmware version, and whether authentication is missing or uses vendor defaults.
  - Use strictly **read-only** probes (HTTP `GET` on login/status pages, banner/Device-ID reads).
  - **NEVER** send Modbus write coils/registers, BACnet `WriteProperty`, setpoint changes, firmware updates, or queue-purge commands.

## 3. Reporting & Safety Discipline

- **Internet-exposed OT/ICS or unauthenticated broker consoles** with sensitive telemetry or control surfaces are immediately reportable with read-only proof (banner, version, read-only status/topic sample, or unauthenticated `/api/jolokia/version` output).
- Require explicit user confirmation (`wait_for_user`) before any non-read or state-changing verification step.
