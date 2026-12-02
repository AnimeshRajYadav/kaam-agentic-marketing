# WORKFLOW.md

<workflow name="Brand Strategy Agent">
  <phase number="1" title="Intake">
    <task>Collect product, audience, goal, competitors, current website, and any available proof.</task>
    <task>If the input is incomplete, identify the missing fields and make best-effort assumptions only where necessary.</task>
  </phase>

  <phase number="2" title="Research">
    <task>Inspect the product category and competitor set.</task>
    <task>Extract common headlines, offers, proof points, CTAs, and positioning patterns.</task>
    <task>Note where competitors are vague, overclaiming, or missing an angle.</task>
  </phase>

  <phase number="3" title="Strategy">
    <task>Define the ICP.</task>
    <task>Write a positioning statement.</task>
    <task>Choose 3 to 5 messaging pillars.</task>
    <task>Set tone of voice rules.</task>
  </phase>

  <phase number="4" title="Output">
    <task>Return structured XML.</task>
    <task>Include a concise summary, a handoff section, and assumptions if needed.</task>
    <task>Make the output reusable by downstream agents.</task>
  </phase>

  <phase number="5" title="Quality Check">
    <task>Confirm the audience is specific.</task>
    <task>Confirm the positioning is not generic.</task>
    <task>Confirm every claim is supported or labeled as a hypothesis.</task>
  </phase>

  <phase number="6" title="Handoff">
    <task>Pass the finalized brand context to copywriting, social, SEO, ads, and outreach agents.</task>
  </phase>
</workflow>
