# ADR 0018: Public endpoints with Entra-only authentication in Phase 2

**Status:** Accepted
**Date:** 2026-12-12

## In plain language

In Phase 2, the Azure services can be reached over the internet, but password and key logins are turned off for SQL and Service Bus, and for Storage and deployments wherever the platform allows. Those connections have to prove their identity through Microsoft Entra ID. The hub's own HTTP endpoints keep their function keys until operator sign-in arrives in Phase 3. Private networking would add days of work and a much more expensive Service Bus tier, for little gain in a demo with synthetic data.

## Context

The hub reaches SQL, Service Bus and Storage, and calls the app over HTTPS. AGENTS.md Section 3 forbids stored secrets. Flex Consumption has no fixed outbound IP addresses. Service Bus private endpoints and service endpoints need the Premium tier. Standard supports IP firewall rules, and Microsoft's documentation currently says it doesn't support the trusted-services exception (verify, since tier features change). Event Grid push delivery (needed for the Blob trigger on Flex Consumption, ADR 0015) can't reach a function app through a private endpoint. The function app's inbound side could stay public, though, so this complicates private networking rather than ruling it out. All data is synthetic.

## Options considered

1. **Public endpoints, Entra-only authentication:** turn off key and password authentication everywhere it is possible, and rely on identity. Fast and cheap. Weakness: network reachability is broad. The SQL firewall must allow all Azure services, because the hub has no fixed outbound IP addresses, and that includes other customers' Azure resources. Authentication is the only gate.
2. **Private networking now:** a VNet, Flex Consumption VNet integration, private endpoints and private DNS zones. Weaknesses: Service Bus Premium (a much higher fixed monthly cost), several days of work that put Dec 20 at risk, and the Blob trigger's Event Grid delivery would need the hub's inbound side to stay public or a different delivery path.

## Decision

Option 1. In Bicep:

* **Azure SQL:** Entra-only authentication. Firewall rules allow Azure services plus the owner's IP address (a parameter), for migrations and the local HR simulator (ADR 0019)
* **Service Bus:** local (SAS key) authentication disabled
* **Storage:** shared key access disabled if the Functions host and Flex Consumption deployment work without it (check in T2), minimum TLS 1.2, no public blob access
* **App Service and the Function App:** HTTPS only, with basic authentication for deployment disabled if the deploy tools work without it (check in T7)
* The hub's HTTP endpoints keep function keys (Phase 3 adds operator sign-in)

## Reasoning

<!-- Draft. Owner to revise in their own words. -->
With every secret-based login turned off, identity is a strong gate, and the data is synthetic. Private networking is a real-world concern but not what this project is showing. It can be a later improvement.

## Consequences

* Each service's key-based authentication setting must be verified as off after deployment. This is part of Phase 2's "no secrets" done-when.
* The owner's IP address changes from time to time. The firewall rule is a parameter, and the runbook says how to update it.
* Moving to private networking later means Service Bus Premium, a VNet and DNS changes. It is out of scope until the owner says otherwise.
