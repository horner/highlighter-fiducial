"""Shared 488 nm axial-profile result for the Graffiti yellow acquisition report."""
from base64 import b64encode
from html import escape
from pathlib import Path
import csv
import json

OUT=Path(__file__).resolve().parents[1]/"outputs/Surface-series"
CSV="Graffiti-yellow-488nm-axial-profile.csv"
FIG="Graffiti-yellow-488nm-axial-profile.png"
RUN=OUT/"Runs/20261212_225926_101108_10x_P3_extended488"


def report_path(path):
    """Resolve an artifact within this report, keeping its portable relative link."""
    if not path.is_file():
        raise FileNotFoundError(path)
    return escape(path.resolve().relative_to(OUT.resolve()).as_posix(), quote=True)


def crossing_text(summary, side):
    edge="lower" if side=="lower" else "upper"
    data=summary[side]["background_run"]
    if not data:
        return f"The {edge}-Z side did not reach three consecutive background-compatible planes."
    indices=data["three_plane_indices"]
    zs=', '.join(f'{z:.2f}' for z in data["three_z_um"])
    text=(f"Moving toward {edge} Z from the near-focus side, planes {indices[0]}, {indices[1]} and {indices[2]} "
          f"were the first three consecutive planes compatible with background (Z {zs} µm).")
    if data['nearer_noncompatible_z_um'] is not None:
        text+=f" The preceding plane at Z {data['nearer_noncompatible_z_um']:.2f} µm exceeded the criterion."
    if data["any_farther_plane_above_rule"]:
        text+=" Some farther planes again exceeded the criterion."
    else:
        text+=" All farther measured planes in that direction also met the criterion."
    return text


def extended_study(summary_path, viewer, primary=True):
    summary=json.loads(summary_path.read_text(encoding="utf8"))
    qc=summary_path.parent
    archive=Path(summary["source"])
    csv_path=qc/"extended-488-planes.csv"
    fig_path=qc/"extended-488-profile.png"
    screenshot=RUN/"02-488-stack-acquisition.png"
    raw,per_plane,plot,configuration,inspect,record=map(report_path,(archive,csv_path,fig_path,screenshot,viewer,summary_path))
    with csv_path.open(newline="",encoding="utf8") as f:
        planes=list(csv.DictReader(f))
    assert len(planes)==summary["plane_count"] and summary["detector"]=="AX"
    assert summary["fluorescence_channels"]==[summary["target_channel"]]
    assert {w for w,power in summary["enabled_lasers_nm_power_pct"]}=={488}
    if primary:
        assert summary["landmark"]["status"]=="matched"
    assert abs(float(planes[0]["ti2_z_um"])-summary["z_low_um"])<.01
    assert abs(float(planes[-1]["ti2_z_um"])-summary["z_high_um"])<.01
    if not primary:
        fine=summary["median_step_um"]<5
        title="Fine sampling near the lower-Z detection threshold" if fine else "Coarse survey toward lower Z"
        compatible=sum(row["compatible_with_reference"].lower()=="true" for row in planes)
        delta=[float(row["net_counts"]) for row in planes]
        measured=(f"Across the full {summary['plane_count']}-plane scan, {compatible} planes matched the reference criterion. "
                  f"Net differences ranged from {min(delta):.3f} to {max(delta):.3f} counts.") if fine else ""
        return f"""
<article class="extended-result">
<h3>{title}</h3>
<p>This same-XY AX series recorded <strong>{summary["plane_count"]} planes</strong> from
Z {summary["z_low_um"]:.2f} to {summary["z_high_um"]:.2f} µm at {summary["median_step_um"]:.0f} µm nominal spacing.
The ink and reference means use the same rectangles as the near-focus scan above. Net fluorescence
was {summary["lowest_plane"]["net_counts"]:.2f} counts at the lowest Z and {summary["highest_plane"]["net_counts"]:.2f} counts at the highest Z.</p>
<p>{crossing_text(summary,"lower")} {measured}</p>
<p class="drop-sources"><a href="{inspect}">Open this plane explorer at full size</a> <a href="{raw}">Native withdrawal stack (ND2)</a>
<a href="{per_plane}" download>Per-plane raw means and criterion results (CSV)</a> <a href="{plot}">Withdrawal profile and example planes</a> <a href="{record}">Acquisition metadata and QC (JSON)</a></p>
<details><summary>Inspect the withdrawal planes here</summary><iframe class="extended-explorer" loading="lazy" title="Explore the 488 nm withdrawal series" src="{inspect}"></iframe></details>
</article>"""
    data=[]
    for i in (0,summary["peak_plane"]-1,len(planes)-1):
        p=planes[i]
        data.append(f'<tr><th scope="row">{i+1}</th><td>{float(p["ti2_z_um"]):.2f}</td>'
                    f'<td>{float(p["ink_counts"]):.2f}</td><td>{float(p["reference_counts"]):.2f}</td>'
                    f'<td>{float(p["net_counts"]):.2f}</td><td>{float(p["percent_of_measured_peak"]):.2f}%</td></tr>')
    fwhm=summary["apparent_fwhm_um"]
    half=(f'The half-maximum crossings are {summary["lower"]["half_maximum_z_um"]:.1f} and '
          f'{summary["upper"]["half_maximum_z_um"]:.1f} µm, giving an apparent fluorescence width of '
          f'<strong>{fwhm:.1f} µm</strong>. Optical blur and surface-height variation across the stripe contribute to this width.'
          if fwhm is not None else 'The recorded range did not bracket both half-maximum crossings.')
    picture=b64encode(fig_path.read_bytes()).decode("ascii")
    return f"""
<article class="extended-result">
<h3>Near-focus scan at point 3</h3>
<p><strong>{summary["plane_count"]} measured planes</strong> extend from stage Z {summary["z_low_um"]:.2f} to {summary["z_high_um"]:.2f} µm in nominal {summary["median_step_um"]:.0f} µm steps. The AX acquired the Graffiti yellow stripe with the dry 10× objective and 488 nm excitation alone. Near-focus texture matched the earlier AX field.</p>
<p>The peak is <strong>plane {summary["peak_plane"]} at Z {summary["peak_z_um"]:.2f} µm</strong>, with {summary["peak_net_counts"]:.1f} mean counts above the nearby reference. Within this scan, the lowest plane retained {summary["lowest_plane"]["net_counts"]:.2f} counts ({summary["lowest_plane"]["percent_of_measured_peak"]:.2f}% of peak), and the highest retained {summary["highest_plane"]["net_counts"]:.2f} counts ({summary["highest_plane"]["percent_of_measured_peak"]:.2f}%). {crossing_text(summary,"lower")} {crossing_text(summary,"upper")}</p>
<p>{half}</p>
<p class="drop-sources"><a href="{inspect}">Open the new plane explorer at full size</a> <a href="{raw}">Original extended AX stack (ND2)</a> <a href="{per_plane}" download>Every plane and both region means (CSV)</a> <a href="{plot}">Full-resolution profile</a> <a href="{configuration}">Acquisition configuration screenshot</a> <a href="{record}">Acquisition metadata and QC (JSON)</a></p>
<iframe class="extended-explorer" loading="lazy" title="Explore each plane of the new 488 nm AX stack" src="{inspect}"></iframe>
<figure><a href="{plot}"><img src="data:image/png;base64,{picture}" alt="Measured fluorescence above local reference across the extended stage Z range, and fixed-contrast images of the lowest, peak and highest planes."></a></figure>
<details><summary>Measured endpoints, peak and background rule</summary>
<div class="drop-table"><table><thead><tr><th>Plane</th><th>Ti2 Z (µm)</th><th>Ink mean</th><th>Off-ink mean</th><th>Net counts</th><th>Peak %</th></tr></thead><tbody>{''.join(data)}</tbody></table></div>
<p>The same two 96 × 256 pixel rectangles were used at each Z. The ink mean is compared with the 95th percentile of 24 same-plane reference-patch means. A plane is compatible with the reference if its ink mean is at or below that cutoff and at most three of its 24 ink patches exceed the cutoff. Three consecutive compatible planes are required for a background crossing. Plane numbers increase with measured Z. These local comparisons describe detectability for this scan and these detector settings.</p></details>
</article>"""


def section():
    new_stack=RUN/"P3-488-Z4052-4372-step2.nd2"
    if not new_stack.is_file():
        raise FileNotFoundError(new_stack)
    summaries={p:json.loads(p.read_text(encoding="utf8")) for p in RUN.rglob("extended-488-summary.json")}
    matches=[p for p,summary in summaries.items() if Path(summary["source"]).resolve()==new_stack.resolve()]
    if len(matches)!=1:
        raise RuntimeError("The extended AX stack requires one verified per-plane analysis before publishing.")
    ordered=matches+sorted((p for p in summaries if p not in matches),key=lambda p:-summaries[p]["median_step_um"])
    extended="".join(extended_study(p,p.with_name("extended-488-viewer.html"),primary=p==matches[0]) for p in ordered)
    repeat=OUT/"Job/Repeat-P3-488.cmd"
    if repeat.is_file():
        extended+=f'<p><a href="{report_path(repeat)}">Open the rerunnable 488 nm acquisition job</a></p>'
    overview=""
    if len(ordered)>1:
        near=summaries[ordered[0]]
        coarse=summaries[ordered[1]]
        lower=coarse["lower"]["background_run"]
        assert lower and coarse["lowest_plane"]["compatible_with_reference"] and not near["upper"]["background_run"]
        count=sum(item["plane_count"] for item in summaries.values())
        overview=f'<p><strong>{count} newly acquired 488 nm planes at Graffiti yellow, point 3.</strong> On the lower-Z side, the ink and off-ink regions first met the coarse survey’s three-plane background criterion at {lower["first_compatible_z_um"]:.2f} µm. The lowest plane ({coarse["z_low_um"]:.2f} µm) differed from the reference by {coarse["lowest_plane"]["net_counts"]:.3f} counts. On the upper side, the stripe still exceeded the reference by {near["highest_plane"]["net_counts"]:.2f} counts at {near["z_high_um"]:.2f} µm. Its upper disappearance plane remains unmeasured.</p>'
        if len(ordered)>2:
            fine=summaries[ordered[2]]
            crossed=fine["lower"]["background_run"]
            if crossed:
                overview+=f'<p>Fine sampling at 2 µm steps first gave three consecutive background-compatible planes starting at <strong>Z {crossed["first_compatible_z_um"]:.2f} µm</strong>. '
                if crossed["any_farther_plane_above_rule"]:
                    overview+='Farther planes crossed back above the criterion, so the low-Z data locate a near-background region with a fluctuating threshold. '
            else:
                with ordered[2].with_name("extended-488-planes.csv").open(encoding="utf-8",newline="") as fh:
                    fine_rows=list(csv.DictReader(fh))
                compatible=sum(r["compatible_with_reference"].lower()=="true" for r in fine_rows)
                overview+=f'<p><strong>The finer scan did not reproduce a single lower cutoff.</strong> At 2 µm spacing, {compatible} of {len(fine_rows)} planes between Z {fine["z_low_um"]:.2f} and {fine["z_high_um"]:.2f} µm matched the nearby background, with no three consecutive matches. '
            overview+=f'The through-focus profile gives an apparent half-maximum width of <strong>{near["apparent_fwhm_um"]:.1f} µm</strong>. Physical dye thickness and disc thickness remain undetermined.</p>'
            combined=RUN/"P3-488-measured-range.png"
            img=b64encode(combined.read_bytes()).decode("ascii")
            overview+=f'<figure><a href="{report_path(combined)}"><img src="data:image/png;base64,{img}" alt="All three 488 nm scans, with a near-focus profile and four native planes from near background through the highest Z."></a><figcaption>All four images use the same contrast. Orange marks the ink region and blue marks the nearby reference.</figcaption></figure>'
    with (OUT/CSV).open(encoding="utf8") as f:
        data=list(csv.DictReader(f))
    groups=[[r for r in data if r["run"]=="Final "+key] for key in ("NSPARC","AX")]
    assert all(len(g)==13 for g in groups)
    rows=[]
    for n,(a,b) in enumerate(zip(*groups),1):
        def values(r):
            return (f'<td>{float(r["ti2_z_um"]):.2f}</td>'
                    f'<td>{float(r["net_counts"]):.1f}</td>'
                    f'<td>{float(r["percent_of_own_final_net_peak"]):.1f}%</td>')
        rows.append(f'<tr><th scope="row">{n}</th>{values(a)}{values(b)}</tr>')
    picture=b64encode((OUT/FIG).read_bytes()).decode("ascii")
    explorer=(Path(__file__).parent/"graffiti-yellow-488-dropoff.html").read_text(encoding="utf8")
    return f"""
<section id="dropoff-488" class="dropoff-block">
<style>
.dropoff-block{{margin-block:2.2rem}}.dropoff-block img{{display:block;width:100%;max-width:950px;height:auto}}.dropoff-block table{{border-collapse:collapse;font-variant-numeric:tabular-nums}}.dropoff-block th,.dropoff-block td{{padding:.38rem .64rem;text-align:right;border-bottom:1px solid #c9d8d4}}.dropoff-block th[scope=row]{{text-align:left}}
.dropoff-block .drop-table{{overflow-x:auto}}.dropoff-block summary{{cursor:pointer;font-weight:600}}.dropoff-block .drop-sources{{display:flex;flex-wrap:wrap;gap:.45rem 1rem}}
.extended-result .extended-explorer{{display:block;width:100%;height:900px;border:1px solid #c9d8d4;border-radius:6px;margin:1rem 0}}
@media(max-width:780px){{.extended-result .extended-explorer{{height:1190px}}}}
@media print{{.extended-result .extended-explorer,.extended-result .drop-sources{{display:none}}}}
.dropoff-block .drop-plane-view{{max-width:760px;--font-size-base:16px;--viz-series-1:#ffb438;--viz-series-2:#12bdcd}}
.drop-plane-view .viz-row{{display:flex;gap:.45rem .9rem;flex-wrap:wrap;align-items:center}}.drop-plane-view .text-small{{font-size:.88rem}}.drop-plane-view .text-muted{{color:#435d62}}
.drop-plane-view button,.drop-plane-view select{{font:inherit;border:1px solid #a9bdb8;background:#fff;border-radius:5px;padding:.3em .6em;color:#174039}}.drop-plane-view input{{accent-color:#16675c}}
@media print{{.drop-plane-view{{display:none}}}}
</style>
<h2>How far does the 488 nm signal extend?</h2>
{overview}
{extended}
<h3>Earlier four-channel acquisitions and high-Z pilot</h3>
<p><strong>In the original 13-plane stacks, the central ink stripe remained above the nearby background throughout the 48 µm sampled.</strong> The lowest and highest NSPARC planes both retained 28% of peak signal. AX retained 22% at the low end and 25% at the high end. These fractions use the same two regions throughout and subtract the off-ink mean separately at each Z.</p>
<div class="drop-plane-view">{explorer}</div><noscript><style>.drop-plane-view{{display:none}}</style></noscript>
<figure><a href="{FIG}"><img src="data:image/png;base64,{picture}" alt="Measured fluorescence versus stage Z for NSPARC and AX, with the first, peak and last NSPARC images at fixed contrast. Both endpoints remain bright in the stripe."></a></figure>
<p><strong>Earlier high-Z recordings.</strong> An NSPARC stack showed a net 56.1 counts at Z 4328.92 µm. A separate nine-plane pilot sampled 4357.00–4373.00 µm. At 4373.00 µm, the central stripe averaged 15.0 counts against 0.20 counts in the nearby reference. The two NSPARC runs had a sampling gap between them. Each pilot is assessed against its own same-plane reference.</p>
<p><strong>Original optical widths.</strong> The NSPARC signal fell to half its peak at about 4278.4 and 4305.1 µm, giving an apparent optical width of <strong>26.7 µm</strong>. The corresponding AX values were 4280.8 and 4308.9 µm, giving <strong>28.1 µm</strong>. A repeat analysis using visible-ink and off-ink regions identified independently from brightfield gave widths of about 29–30 µm. Half-height crossings are linear interpolations between measured planes, spaced 4 µm apart in these older data.</p>
<p>Estimating physical dye thickness would also require characterizing the axial response of the microscope through this mount. <a href="https://onlinelibrary.wiley.com/doi/10.1111/j.1365-2818.2007.01718.x">Experimental measurements of the axial response to a thin fluorescent layer</a></p>
<details><summary>Counts and percentages for the original 13 planes</summary>
<p>On the native 512 × 512 grid, the ink strip spans columns 208–303 and the off-ink reference spans 32–127. Both span rows 128–383. Coordinates start at zero. Each mean uses 24,576 raw pixels. To check background variation, the reference was also divided into 24 non-overlapping 32 × 32 patches. The mean stripe signal exceeded even the largest reference-patch mean in every final plane on both detectors.</p>
<div class="drop-table"><table><thead><tr><th rowspan="2" scope="col">Plane</th><th colspan="3" scope="colgroup">NSPARC</th><th colspan="3" scope="colgroup">AX</th></tr>
<tr><th>Z (µm)</th><th>Net counts</th><th>Peak %</th><th>Z (µm)</th><th>Net counts</th><th>Peak %</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>
<p class="drop-sources"><a href="{CSV}" download>Download per-plane raw means and background measurements</a><a href="Runs/20261212_185315_819341_10x_nsparc_pilot/10x_nsparc_pilot.nd2">High-Z NSPARC pilot</a><a href="Runs/20261212_190354_563385_10x_nsparc_pilot/10x_nsparc_pilot.nd2">Earlier near-focus NSPARC stack</a></p>
</section>"""
