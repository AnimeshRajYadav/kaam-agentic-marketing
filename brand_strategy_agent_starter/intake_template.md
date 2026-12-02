# Intake Template

Fill this in per startup. Anything you leave blank becomes a labeled `<assumption>` in the output, not a hidden guess.

```xml
<intake>
  <startup_name></startup_name>
  <product_description></product_description>
  <target_audience></target_audience>
  <primary_goal></primary_goal>
  <business_model></business_model>
  <competitors>
    <competitor>
      <name></name>
      <url></url>
    </competitor>
  </competitors>
  <current_website_or_draft></current_website_or_draft>
  <proof_assets></proof_assets>
  <constraints>
    <tone_preference></tone_preference>
    <words_to_avoid></words_to_avoid>
    <regulatory_limits></regulatory_limits>
  </constraints>
</intake>
```

## Field guide

- **startup_name** — Used as the memory key. Reuse the same name across runs to keep strategy consistent.
- **product_description** — One paragraph. What it does, not what it aspires to.
- **target_audience** — Role + segment + company size. Vague audience = vague output.
- **primary_goal** — Pick one: launch, raise, signups, demo bookings, paid conversion, retention.
- **business_model** — SaaS, marketplace, services, prosumer, B2B2C, etc.
- **competitors** — At least 2. URLs let the agent run Tavily / Firecrawl against them.
- **current_website_or_draft** — Paste raw copy if it exists. The agent will compare its draft to yours.
- **proof_assets** — Anything real: testimonials, metrics, screenshots, named customers, reviews.
- **constraints** — Tone you want, words you forbid, any regulatory must-avoid claims.
