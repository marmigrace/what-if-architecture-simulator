# Design Brief: HR Policy Lookup Portal

**Owner:** People Technology Team · **Target go-live:** Next month · **Environment:** Azure (UK South)

## 1. Purpose
An internal portal where employees search HR policies (leave, travel, expenses) and get a summarised answer with a link to the source policy PDF.

## 2. Users & Traffic
- ~8,000 employees; bursty usage (Monday mornings, start of month), typically < 5 requests/second, near zero at night and weekends.
- Access via the corporate SSO (Entra ID) only.

## 3. Proposed Architecture
- **Front end:** Azure Static Web Apps (Standard) with Entra ID authentication. Reachable over the internet but requires corporate sign-in.
- **Compute:** Azure Functions (Flex Consumption) for the search API, scale-to-zero.
- **Data:** Policy PDFs and a JSON search index stored in a single Azure Storage account using locally redundant storage (LRS), single-zone.
- **Identity & secrets:** Functions use a system-assigned managed identity to read Storage; no keys or connection strings in config.
- **Access control:** Any authenticated employee can read all policies; HR editors group can upload via a separate admin page.
- **Observability:** Application Insights enabled with default health checks.
- **Cost:** All resources tagged with `cost-center`, `owner`, `environment`, `application`. A single dev environment auto-shuts down nightly.

## 4. Data
Published HR policies only. No employee personal records are stored.

## 5. Out of Scope
Multi-region deployment; policy authoring workflow.
