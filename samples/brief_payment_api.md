# Design Brief: Payment Settlement API

**Owner:** Payments Platform Team · **Target go-live:** Q2 · **Environment:** Azure (West Europe)

## 1. Purpose
Expose a customer-facing REST API that lets merchants query settlement status and trigger payouts. A partner payment processor (AcmePay) calls back into our platform via a webhook when a settlement batch completes.

## 2. Users & Traffic
- ~2,000 merchants, peak of 400 requests/second during end-of-day settlement windows (17:00–19:00 CET), near-idle overnight.
- Merchants call the API directly over the public internet using OAuth client credentials.

## 3. Proposed Architecture
- **Compute:** Azure App Service (Premium v3, 2 instances) running a .NET 8 API, exposed directly on its public `*.azurewebsites.net` hostname with a custom domain. No gateway in front for v1.
- **Data:** Azure SQL Database, Business Critical 8 vCore, deployed in a single zone. The server has a public endpoint with firewall rules allowing the App Service outbound IPs and the team's office IP range for troubleshooting.
- **Partner integration:** The AcmePay webhook signing secret and outbound API key are hardcoded in `appsettings.Production.json` and committed to the repo so deployments are simple. Webhook payloads are processed synchronously in the HTTP request.
- **Secrets & identity:** The API connects to SQL using a SQL login (username/password in the same config file).
- **Logging:** Application logs go to the App Service file system; we'll look at centralised logging after go-live.
- **Environments:** Dev, Test and Prod are full copies of the same SKUs, running 24/7.

## 4. Data
Settlement records include merchant bank account numbers, payout amounts, and cardholder transaction references.

## 5. Out of Scope (v1)
Disaster recovery, cost reporting, and load testing will be addressed in a later phase.

## 6. Open Questions
- Do we need a second region before launch?
