---
layout: default
title: About
weight: 1
---

<div class="intro-heading" markdown="1">

# Hi! I'm Andrew.

<button class="headshot-image" type="button" aria-label="Open headshot fullscreen"><img src="{{ '/assets/img/portrait.png' | relative_url }}" alt="Andrew R. Williams" width="180" height="180"></button>
</div>

I work on AI systems for decision support under uncertainty.
I'm doing my Ph.D. under [Irina Rish](https://www.irina-rish.com/home) and [Nicolas Chapados](https://chapados.ca/) at <a href="https://mila.quebec/en/">Mila – Québec AI Institute</a> and <a href="https://www.umontreal.ca/">Université de Montréal</a>.

I focus on:
* Evaluation design for contextual tasks, i.e. tasks with unstructured but semantically relevant data
* Multi-agent systems, such as climate-economic negotiations and tacit collusion
* Systems to help bridge academic research with policy evidence needs

## Selected projects

{% include projects.html %}

## Experience

{% assign experience = site.data.career.roles | where_exp: 'role', 'role.id contains "role-"' %}
{% include roles.html roles=experience %}

## Education

{% assign education = site.data.career.roles | where_exp: 'role', 'role.id contains "education-"' %}
{% include roles.html roles=education %}
