# What's your usage of Generative AI?

We hear a lot from experts about what generative AI is doing to research — much less from the people who actually use it day to day, or who deliberately choose not to. This repository holds a short **anonymous survey** put together at the [Institut de Neurosciences de la Timone](https://www.int.univ-amu.fr/) (Marseille, France) for researchers, students and engineers: which steps of your work you use AI for, which ones you keep it away from, how much you trust its answers, and whether you consider that use justifiable given its ecological and social costs.

The poll ran from **30 November to 7 December 2026** and collected **402 responses**. Every answer was useful, "never" included; roles and fields were grouped broadly to further protect anonymity. It should take less than three minutes to fill in, and it is still open to ideas for the next iteration.

- **Take the survey**: <https://framaforms.org/whats-your-usage-of-generative-ai-1795446216>

## Results

The results page — charts of models used, usage frequency by role, task-level use by field, confidence vs. self-rated expertise, ethical justifiability, monthly spending and correlations — is published on the main results page:

- **Results**: <https://conect-int.github.io/2026-12_Usage_of_Generative_AI/>

Headline numbers: 402 responses · 74% use AI frequently or every day · 63% pay for a subscription · 1 model used per person (median).

## Where the survey was announced

- Mastodon : https://neuromatch.social/@laurentperrinet/117706702668979241
- [comp-neuro mailing list — announcement](https://lists.cnsorg.org/hyperkitty/list/comp-neuro@lists.cns.org/message/5U5YPRU6NSDSUXM5VHBGNRWLHO2JNHXW/)
- [RISC échos — announcement](https://risc.cnrs.fr/echos/9681264)
- [Bluesky](https://bsky.app/profile/laurentperrinet.bsky.social/post/3n3kcwdd25s2h)

## Files in this repository

| File | Description |
|---|---|
| `whats_your_usage_of_generative_ai_.tsv` | Raw survey export (as received from Framaforms) |
| `survey.ipynb` | Analysis notebook — reads the TSV, draws the charts, regenerates `index.html` |
| `index.html` | The published results page (all charts embedded) |
| `requirements.txt` | Python dependencies of the notebook |

## Environment

The analysis is a Jupyter notebook; its dependencies are listed in `requirements.txt`.
To (re)create the environment and regenerate the results page:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
jupyter lab survey.ipynb
```

Then run all cells (*Kernel → Restart & Run All*): the notebook rewrites `index.html`
next to the `.tsv`. The `.venv/` folder is local and git-ignored.

## Caveats

- **Self-selected sample.** Responses came through mailing lists and social media; this is a convenience sample, not a representative survey of any population.
- **Anonymous and unverified.** Nobody can be checked for duplicates, or even for being a researcher — the anonymity that protects respondents also limits what we can verify.
- **Self-reported.** Usage is what people say they do, not measured behaviour; roles and fields were grouped broadly.
- **A snapshot in a fast-moving ecosystem.** The poll closed on 7 December 2026; the picture will already be partly outdated by the time you read this.
- **Exclusions.** Respondents who chose "I prefer not to answer" for role or field are left out of the by-role and by-field charts.

Found an error, a misleading chart, or want to discuss the results? Please [open an issue](https://github.com/CONECT-INT/2026-12_Usage_of_Generative_AI/issues) on this repository.

---

Laurent Perrinet — [INT (UMR 7289)](https://www.int.univ-amu.fr/) AMU/CNRS · <https://laurentperrinet.github.io/>