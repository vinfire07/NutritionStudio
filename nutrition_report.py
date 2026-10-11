"""Self-contained HTML nutrition report rendering."""
import html as html_lib
import datetime
import math
import re
from dataclasses import dataclass
from nutrition_settings import DEVELOPER_CREDIT
from nutrition_calculations import (MACROS, LBS_TO_KG_RATIO, calculation_breakdown_sections,
    summarize_recorded_weight, reconcile_report_energy, macro_reference_status)

REPORT_TEMPLATE = """<!DOCTYPE html>
<html lang="en" class="{{REPORT_THEME_CLASS}}">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
    <title>Nutrition Studio | Daily Report - {{CLIENT_NAME}} - {{REPORT_DATE}}</title>
    <style>
        /* Nutrition Studio | responsive, self-contained report styles */
        *, *::before, *::after { box-sizing: border-box; }
        html { color-scheme: light; }
        body, h1, h2, h3, p { margin: 0; }
        :root {
            --body-bg: #eef3f7;
            --card-light: #fff;
            --surface-soft: #f4f8fb;
            --surface-alt: #eaf3fa;
            --border-color: #d8e3eb;
            --primary-bg: #123d62;
            --secondary-bg: #19537d;
            --accent-blue: #136da1;
            --accent-red: #b94043;
            --accent-orange: #925e10;
            --accent-green: #16744e;
            --text-main: #22354a;
            --text-muted: #566b7c;
            --heading: #102b44;
            --header-text: #fff;
            --header-muted: #d8e9f3;
            --stripe: #f5f9fc;
            --table-head: #deedf7;
            --table-head-text: #143b58;
            --shadow: 0 16px 50px rgba(22, 50, 78, .10);
            --success-bg: #eaf8f0; --success-line: #b8dfc7; --success-text: #17613f;
            --warning-bg: #fff6e4; --warning-line: #eed7aa; --warning-text: #825309;
            --danger-bg: #fff0f0; --danger-line: #efc6c7; --danger-text: #913334;
            --info-bg: #ebf6fd; --info-line: #bad7ed; --info-text: #135f8e;
        }
        html.theme-dark {
            color-scheme: dark;
            --body-bg: #0b1722;
            --card-light: #142635;
            --surface-soft: #1a3040;
            --surface-alt: #1d3b50;
            --border-color: #355163;
            --primary-bg: #153d59;
            --secondary-bg: #215779;
            --accent-blue: #83caff;
            --accent-red: #ffaaa9;
            --accent-orange: #f6c875;
            --accent-green: #91e0b3;
            --text-main: #e5eef5;
            --text-muted: #b3c9d9;
            --heading: #f0f7fc;
            --header-text: #fff;
            --header-muted: #d9ebf6;
            --stripe: #1a3040;
            --table-head: #213f54;
            --table-head-text: #e7f5ff;
            --shadow: 0 18px 50px rgba(0, 0, 0, .26);
            --success-bg: #1e4135; --success-line: #357157; --success-text: #a4ecc1;
            --warning-bg: #493b25; --warning-line: #76613c; --warning-text: #ffe1a2;
            --danger-bg: #493038; --danger-line: #81535b; --danger-text: #ffc5c7;
            --info-bg: #213c50; --info-line: #376782; --info-text: #b8e4ff;
        }
        body {
            background: var(--body-bg); color: var(--text-main);
            font: 14px/1.6 -apple-system, BlinkMacSystemFont, 'Helvetica Neue', 'Segoe UI', Arial, sans-serif;
            padding: 20px 16px 40px;
        }
        .container {
            background: var(--card-light); max-width: 1120px; margin: 0 auto;
            border: 1px solid var(--border-color); border-radius: 16px;
            overflow: hidden; box-shadow: var(--shadow);
        }
        .report-actions {
            display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
            gap: 12px; max-width: 1120px; margin: 0 auto 12px;
            color: var(--text-muted); font-size: 12px;
        }
        .report-actions strong { color: var(--text-main); }
        .print-button {
            font: inherit; font-size: 13px; font-weight: 650; line-height: 1.4; cursor: pointer;
            padding: 9px 16px; color: #fff; border: 1px solid #155e8b;
            background: #146e9c; border-radius: 9px;
        }
        .print-button:hover, .print-button:focus-visible { background: #115779; outline-offset: 3px; }
        .header {
            background: linear-gradient(122deg, #103e60, #126b9b 75%, #0e7895);
            color: var(--header-text); padding: 30px 32px 28px; position: relative;
        }
        .header::after {
            content: ''; height: 4px; position: absolute; bottom: 0; left: 0; right: 0;
            background: linear-gradient(90deg, #5cc9f0, #72d7bd);
        }
        .header-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
        .brand-eyebrow { font-size: 12px; font-weight: 750; letter-spacing: 2.2px;  color: #bcf0ff; }
        .report-title { font-size: clamp(23px, 3vw, 32px); line-height: 1.17; font-weight: 790; letter-spacing: -.5px; margin-top: 5px; }
        .report-subtitle { font-size: 12px; color: var(--header-muted); margin-top: 5px; }
        .report-date-box { background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.25); border-radius: 10px; padding: 10px 14px; text-align: right; flex: 0 0 auto; }
        .report-date-label { color: var(--header-muted); font-size: 12px; letter-spacing: 1.2px;  }
        .report-date-value { font-size: 15px; font-weight: 720; }
        .header-client { margin-top: 24px; border-top: 1px solid rgba(255,255,255,.24); padding-top: 18px; }
        .client-name { font-size: 19px; font-weight: 720; line-height: 1.35; margin-bottom: 10px; }
        .client-meta { display: flex; gap: 7px; flex-wrap: wrap; }
        .client-meta-item { background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.18); padding: 5px 10px; border-radius: 8px; font-size: 13px; color: #e0f1fa; }
        .client-meta-item span { color: #fff; font-weight: 670; }
        .section { padding: 24px 32px; border-bottom: 1px solid var(--border-color); }
        .section-title { display: flex; align-items: center; gap: 10px; font-size: 14px; font-weight: 770; line-height: 1.3; color: var(--heading); margin-bottom: 15px; letter-spacing: -.15px; }
        .section-title::before { content: ''; display: block; height: 21px; width: 4px; border-radius: 3px; background: #1c8cbd; flex-shrink: 0; }
        .divider { display: none; }
        .metrics-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
        .metric-card {
            border: 1px solid var(--border-color); background: var(--surface-soft);
            border-radius: 12px; padding: 18px 14px; min-width: 0;
        }
        
        .metric-label { letter-spacing: .1px; font-size: 12px; font-weight: 710; color: var(--text-muted); line-height: 1.4; min-height: 28px; }
        .metric-value { color: var(--heading); font-variant-numeric: tabular-nums; font-size: clamp(21px, 2.3vw, 27px); font-weight: 800; letter-spacing: -.7px; line-height: 1.2; margin-top: 8px; }
        .metric-unit { font-size: 13px; color: var(--text-muted); margin-top: 4px; }
        
        
        
        
        .metric-footnote { margin-top: 14px; font-size: 13px; color: var(--text-muted); line-height: 1.7; }
        .trend-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-top: 14px; }
        .trend-card { background: var(--card-light); border: 1px solid var(--border-color); border-radius: 11px; padding: 14px; display: flex; gap: 11px; align-items: center; min-width: 0; }
        .trend-card-icon { border-radius: 9px; padding: 8px; background: var(--surface-soft); font-size: 20px; }
        .tc-label { font-size: 12px; font-weight: 720; letter-spacing: .4px; color: var(--text-muted); }
        .tc-value { font-size: 16px; font-weight: 760; color: var(--heading); font-variant-numeric: tabular-nums; }
        .tc-delta { font-size: 13px; color: var(--text-muted); }
        .text-green { color: var(--accent-green); } .text-red { color: var(--accent-red); }
        .text-orange { color: var(--accent-orange); } .text-muted { color: var(--text-muted); }
        .summary-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
        .summary-card { background: var(--card-light); border: 1px solid var(--border-color); border-radius: 12px; padding: 16px 17px; min-width: 0; display: flex; flex-direction: column; justify-content: space-between; gap: 8px; }
        .energy-card { grid-column: 1 / -1; }
        .sc-label { font-size: 13px; font-weight: 740; color: var(--text-muted); letter-spacing: .4px;  }
        
        
        .sc-sub { font-size: 13px; color: var(--text-muted); margin-top: 2px; }
        .sc-badge { display: inline-block; align-self: flex-start; background: var(--surface-alt); border: 1px solid var(--border-color); border-radius: 20px; font-size: 12px; font-weight: 740; line-height: 1.5; padding: 4px 10px; color: var(--text-main); margin-top: 6px; }
        .card-green { border-left: 4px solid #35a875; } .card-red { border-left: 4px solid #d67273; }
        .card-yellow { border-left: 4px solid #e4b352; } .card-neutral { border-left: 4px solid #90a3b4; }
        .card-info { border-left: 4px solid #57aad1; }
        .card-green .sc-badge { background: var(--success-bg); border-color: var(--success-line); color: var(--success-text); }
        .card-red .sc-badge { background: var(--danger-bg); border-color: var(--danger-line); color: var(--danger-text); }
        .card-yellow .sc-badge { background: var(--warning-bg); border-color: var(--warning-line); color: var(--warning-text); }
        .card-info .sc-badge { background: var(--info-bg); border-color: var(--info-line); color: var(--info-text); }
        .progress-wrap { margin-top: 8px; }
        .progress-bar-bg { height: 9px; background: var(--surface-alt); border: 1px solid var(--border-color); border-radius: 6px; overflow: hidden; }
        .progress-bar-fill { height: 100%; border-radius: 6px; }
        .progress-label { display: flex; justify-content: space-between; gap: 7px; flex-wrap: wrap; color: var(--text-muted); font-size: 12px; margin-top: 6px; }
        .status-legend { color: var(--text-muted); font-size: 13px; margin-top: 12px; }
        
        
          
        .calculation-print-only { display: none; }
        /* Native details/summary provides offline, keyboard-accessible disclosure. */
        .calculation-panel {
            border: 1px solid var(--border-color); border-radius: 12px;
            background: var(--card-light); overflow: hidden;
        }
        .calculation-panel > summary {
            cursor: pointer; list-style: none; display: flex; align-items: center;
            gap: 12px; padding: 16px 18px; background: var(--surface-soft);
            color: var(--heading); user-select: none;
        }
        .calculation-panel > summary::-webkit-details-marker { display: none; }
        .calculation-panel > summary:focus-visible {
            outline: 3px solid var(--accent-blue); outline-offset: -3px;
        }
        .calculation-chevron {
            width: 27px; height: 27px; border-radius: 8px; flex: 0 0 auto;
            display: inline-flex; align-items: center; justify-content: center;
            background: var(--surface-alt); color: var(--accent-blue);
            font-size: 17px; font-weight: 800;
        }
        .calculation-chevron::before { content: '+'; }
        .calculation-panel[open] .calculation-chevron::before { content: '−'; }
        .calculation-headings { flex: 1; min-width: 0; }
        .calculation-title { font-weight: 780; font-size: 14px; line-height: 1.4; }
        .calculation-subtitle { color: var(--text-muted); font-size: 13px; font-weight: 450; margin-top: 2px; }
        .calculation-toggle { color: var(--accent-blue); font-weight: 720; font-size: 13px; white-space: nowrap; }
        .calculation-toggle .show-when-open { display: none; }
        .calculation-panel[open] .calculation-toggle .show-when-open { display: inline; }
        .calculation-panel[open] .calculation-toggle .show-when-closed { display: none; }
        .calculation-body { border-top: 1px solid var(--border-color); padding: 17px; }
        .calculation-intro { margin-bottom: 15px; color: var(--text-muted); font-size: 12px; }
        .calculation-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
        .calculation-item {
            min-width: 0; border: 1px solid var(--border-color); border-radius: 9px;
            background: var(--surface-soft); padding: 13px 15px;
        }
        .calculation-item h3 { color: var(--heading); font-weight: 760; font-size: 12px; margin: 0 0 7px; }
        .calculation-item p { font-size: 13px; line-height: 1.68; color: var(--text-main);
            white-space: pre-line; overflow-wrap: anywhere; }
        .meal-block { margin-bottom: 22px; }
        .meal-header { display: flex; align-items: center; gap: 9px; margin-bottom: 9px; }
        .meal-icon { font-size: 18px; } .meal-label { font-size: 15px; font-weight: 780; color: var(--heading); }
        .meal-label-line { flex: 1; height: 1px; background: var(--border-color); }
        .table-responsive { border: 1px solid var(--border-color); border-radius: 10px; width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }
        table { width: 100%; min-width: 670px; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
        /* The three meals and the standalone grand total share an identical
           seven-column grid, regardless of their different cell contents. */
        .nutrient-table { table-layout: fixed; }
        .grand-total-table .grand-total-title { font-size: 12px; letter-spacing: .65px; text-align: left; }
        thead { background: var(--table-head); color: var(--table-head-text); }
        thead th { font-size: 12px; letter-spacing: .2px; font-weight: 760; padding: 11px 9px; text-align: right; white-space: normal; }
        thead th:first-child, tbody th.food-name, tbody td:first-child { text-align: left; }
        tbody tr:nth-child(even) { background: var(--stripe); }
        tbody td { padding: 10px 9px; border-bottom: 1px solid var(--border-color); text-align: right; color: var(--text-main); }
        tbody tr:last-child td, tbody tr:last-child th { border-bottom: none; }
        tbody th.food-name { padding: 10px 9px; border-bottom: 1px solid var(--border-color); text-align: left; overflow-wrap: anywhere; color: var(--heading); font-weight: 640; }
        td.food-sub { color: var(--text-muted); font-size: 13px; }
        .subtotal-row td { background: var(--surface-alt); font-weight: 770; color: var(--heading); border-top: 2px solid var(--border-color); }
        .grand-total-table { border: 1px solid #2982af; box-shadow: inset 0 0 0 1px #2982af; }
        .grand-total-table thead th { background: var(--surface-alt) !important; color: var(--heading); }
        .notes-box { border: 1px solid var(--border-color); border-left: 4px solid #54a7c9; border-radius: 10px; padding: 18px; background: var(--surface-soft); font-size: 12px; line-height: 1.8; color: var(--text-main); }
        .notes-list { list-style: none; margin: 0; padding: 0; }
        .notes-list li + li { margin-top: 14px; }
        .notes-box strong { color: var(--heading); } .notes-box em { color: var(--accent-blue); }
        .footer { background: var(--surface-soft); padding: 22px 32px; font-size: 13px; color: var(--text-muted); text-align: center; line-height: 1.8; }
        .footer strong { color: var(--heading); }
        .footer-developer { display: block; color: var(--heading); font-weight: 760; font-size: 12px; margin-top: 7px; }
        @media (max-width: 800px) {
            .metrics-grid { grid-template-columns: repeat(2, minmax(0,1fr)); }
            .trend-grid { grid-template-columns: 1fr; }
        }
        @media (max-width: 570px) {
            body { padding: 0 0 28px; }
            .container { border-radius: 0; border-left: 0; border-right: 0; }
            .report-actions { padding: 12px; margin-bottom: 0; }
            .header { padding: 25px 18px; }
            .header-top { flex-direction: column; }
            .report-date-box { align-self: flex-start; text-align: left; }
            .section { padding: 20px 16px; }
            .metrics-grid { gap: 9px; }
            .summary-grid { grid-template-columns: 1fr; }
            .energy-card { grid-column: 1 / -1; }
            
            .calculation-grid { grid-template-columns: 1fr; }
            .calculation-panel > summary { padding: 13px; gap: 9px; }
            .calculation-body { padding: 12px; }
            .calculation-toggle { font-size: 12px; }
            .footer { padding: 20px 16px; }
        }
        /* The on-screen report follows the saved application theme, but print is always light. */
        @page { size: A4 landscape; margin: 11mm; }
        @media print {
            html.theme-dark, html.theme-light {
                color-scheme: light;
                --body-bg: #fff; --card-light: #fff; --surface-soft: #f3f7fa;
                --surface-alt: #eaf3fa; --border-color: #cbd9e2;
                --primary-bg: #123d62; --secondary-bg: #19537d;
                --accent-blue: #136da1; --accent-red: #b94043;
                --accent-orange: #925e10; --accent-green: #16744e;
                --text-main: #22354a; --text-muted: #566b7c; --heading: #102b44;
                --stripe: #f5f9fc; --table-head: #deedf7; --table-head-text: #143b58;
                --success-bg: #eaf8f0; --success-line: #b8dfc7; --success-text: #17613f;
                --warning-bg: #fff6e4; --warning-line: #eed7aa; --warning-text: #825309;
                --danger-bg: #fff0f0; --danger-line: #efc6c7; --danger-text: #913334;
                --info-bg: #ebf6fd; --info-line: #bad7ed; --info-text: #135f8e;
            }
            *, *::before, *::after { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
            body { padding: 0; background: #fff; color: #22354a; font-size: 12px; }
            .report-actions { display: none !important; }
            .container { max-width: none; box-shadow: none; border: 0; border-radius: 0; overflow: visible; }
            .header { padding: 12px 15px; background: #eef5fa !important; color: #102b44 !important; border-bottom: 2px solid #2a8ab6; }
            .header::after { display: none; }
            .brand-eyebrow, .report-subtitle, .report-date-label { color: #335f79 !important; }
            .client-name, .client-meta-item span, .report-date-value { color: #102b44 !important; }
            .report-title { color: #102b44; font-size: 20px; }
            .header-client { margin-top: 9px; padding-top: 7px; border-top: 1px solid #cedde8; }
            .client-meta-item, .report-date-box { background: #fff !important; border: 1px solid #cbd9e2; color: #335169 !important; padding: 3px 6px; }
            .client-name { font-size: 13px; margin-bottom: 5px; }
            .section { padding: 8px 13px; }
            .section-title { font-size: 13px; margin-bottom: 6px; }
            .metrics-grid { grid-template-columns: repeat(4, minmax(0,1fr)); gap: 7px; }
            .metric-card { padding: 9px; }
            .metric-label { min-height: 0; font-size: 9px; }
            .metric-value { font-size: 18px; margin-top: 3px; }
            
            .metric-unit, .metric-footnote, .tc-label, .tc-delta { font-size: 9px; }
            .trend-grid { grid-template-columns: repeat(3, minmax(0,1fr)); gap: 7px; margin-top: 7px; }
            .trend-card { padding: 8px; }
            .summary-grid { grid-template-columns: repeat(3, minmax(0,1fr)); gap: 7px; }
            .summary-card { padding: 7px 8px; gap: 2px; }
            .energy-card { grid-column: 1 / -1; }
            .section-title { break-after: avoid; page-break-after: avoid; }
            
            .sc-badge { padding: 2px 6px; }
            .meal-block, .trend-card, .metric-card, .summary-card, .notes-box { break-inside: avoid; page-break-inside: avoid; }
            .meal-block { margin-bottom: 8px; }
            .table-responsive { overflow: visible; }
            table { min-width: 0; table-layout: fixed; width: 100%; font-size: 9px; }
            thead { display: table-header-group; }
            tr { break-inside: avoid; page-break-inside: avoid; }
            thead th, tbody td { padding: 5px 5px; white-space: normal; overflow-wrap: anywhere; }
            /* Shared colgroups keep numeric columns aligned in print too. */
            /* Flatten the disclosure in print so long formulas paginate cleanly. */
            .calculation-panel { display: none !important; }
            .calculation-print-only { display: block; }
            .calculation-print-title { font-size: 12px; font-weight: 800; color: var(--heading);
                border-bottom: 2px solid var(--border-color); padding: 7px 0; margin-bottom: 7px;
                break-after: avoid; page-break-after: avoid; }
            .calculation-title { font-size: 13px; }
            .calculation-subtitle { font-size: 9px; }
            .calculation-toggle { display: none; }
            .calculation-chevron { width: 19px; height: 19px; font-size: 12px; }
            .calculation-body { padding: 5px 10px; border-top: 0; }
            .calculation-intro { font-size: 9px; margin-bottom: 7px; }
            .calculation-grid { display: block; }
            .calculation-item { display: inline-block; vertical-align: top;
                width: 48%; margin: 0 1% 6px 0;
                padding: 8px; break-inside: avoid; page-break-inside: avoid; }
            .calculation-item h3 { font-size: 9px; margin-bottom: 4px; }
            .calculation-item p { font-size: 8.5px; line-height: 1.38; }
            /* The print-only content is always present, even when on-screen details are closed. */
            .notes-box { font-size: 9px; padding: 8px; line-height: 1.45; }
            .footer { padding: 6px; font-size: 8px; break-inside: avoid; }
        }

        .report-nav { display: flex; flex-wrap: wrap; gap: 8px; padding: 16px 32px; border-bottom: 1px solid var(--border-color); }
        .report-nav a { color: var(--accent-blue); background: var(--surface-soft); border: 1px solid var(--border-color); border-radius: 7px; padding: 7px 10px; font-size: 13px; text-decoration: none; }
        .report-nav a:hover { text-decoration: underline; }
        .report-nav a:focus-visible, .table-responsive:focus-visible { outline: 3px solid var(--accent-blue); outline-offset: 2px; }
        .section { scroll-margin-top: 16px; }
        .client-name, .client-meta-item, .sc-label { overflow-wrap: anywhere; }
        .metric-card { padding: 13px 16px; }
        .metric-label { min-height: 0; font-size: 13px; }
        .metric-value { font-size: 23px; }
        .metric-unit { font-size: 13px; font-weight: 500; }
        .sc-label { font-size: 15px; font-weight: 750; letter-spacing: 0; }
        .summary-card { justify-content: flex-start; gap: 6px; padding: 12px; }
        .summary-card .progress-wrap { margin-top: 0; }
        .comparison-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; margin: 0; }
        .comparison-grid > div { min-width: 0; }
        .comparison-grid dt { font-size: 12px; color: var(--text-muted); }
        .comparison-grid dd { margin: 2px 0 0; font-size: 18px; font-weight: 750; line-height: 1.3; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
        .comparison-intake { grid-column: 1 / -1; }
        .comparison-intake dd { font-size: 24px; color: var(--heading); }
        .comparison-unit { font-size: 12px; font-weight: 500; }
        .energy-card { display: grid; grid-template-columns: minmax(0, 1fr) auto; column-gap: 20px; }
        .energy-card > .sc-label, .energy-card > .progress-wrap, .energy-card > .sc-sub { grid-column: 1 / -1; }
        .energy-card .comparison-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
        .energy-card .comparison-intake { grid-column: auto; }
        .energy-card .card-status { align-self: center; }
        .card-status { margin-top: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
        .status-caption { font-size: 12px; color: var(--text-muted); }
        .sc-badge { margin-top: 0; font-size: 12px; padding: 3px 7px; }
        .summary-card > .sc-sub { margin-top: auto; line-height: 1.5; }
        .table-scroll-hint { display: none; color: var(--text-muted); font-size: 13px; margin-bottom: 12px; }
        .empty-meal { text-align: center; color: var(--text-muted); font-style: italic; }
        .table-responsive tbody tr { background: var(--card-light); }
        .table-responsive tbody tr:nth-child(even) { background: var(--stripe); }
        .table-responsive thead th:first-child { position: sticky; left: 0; z-index: 2; background: var(--table-head); }
        .table-responsive tbody th.food-name { position: sticky; left: 0; z-index: 1; background: inherit; }
        .table-responsive .subtotal-row td:first-child { position: sticky; left: 0; z-index: 1; }
        .grand-total-table thead th:first-child { position: static; }
        .calculation-headings > span { display: block; }
        .calculation-panel { margin-top: 16px; }
        @media (max-width: 900px) {
            .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .energy-card { display: flex; }
            .energy-card .card-status { align-self: auto; }
        }
        @media (max-width: 570px) {
            .report-nav { padding: 12px 16px; }
            .summary-grid { grid-template-columns: 1fr; }
            .table-scroll-hint { display: block; }
            .nutrient-table col:nth-child(1) { width: 30% !important; }
            .nutrient-table col:nth-child(2) { width: 11% !important; }
            .nutrient-table col:nth-child(3) { width: 15% !important; }
            .nutrient-table col:nth-child(4), .nutrient-table col:nth-child(5) { width: 12% !important; }
            .nutrient-table col:nth-child(6), .nutrient-table col:nth-child(7) { width: 10% !important; }
            .energy-card .comparison-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .energy-card .comparison-intake { grid-column: 1 / -1; }
            .calculation-panel > summary { flex-wrap: wrap; }
        }
        @media print {
            .report-nav, .table-scroll-hint { display: none !important; }
            .metrics-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .summary-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
            .energy-card { grid-column: 1 / -1; }
            .summary-card { padding: 8px; gap: 5px; }
            .energy-card { display: grid; }
            .comparison-grid dt, .status-caption, .sc-badge { font-size: 10px; }
            .comparison-grid dd { font-size: 14px; }
            .comparison-intake dd { font-size: 18px; }
            .sc-sub, .progress-label, .status-legend, .metric-footnote { font-size: 10px; }
            .comparison-unit { font-size: 10px; }
            .meal-block { break-inside: auto; page-break-inside: auto; }
            .meal-header { break-after: avoid; page-break-after: avoid; }
            .table-responsive { overflow: visible; border-radius: 0; }
            .table-responsive thead th:first-child, .table-responsive tbody th.food-name,
            .table-responsive .subtotal-row td:first-child { position: static; }
            .nutrient-table thead th, .nutrient-table tbody td, .nutrient-table tbody th { padding: 6px; font-size: 11px; white-space: normal; overflow-wrap: anywhere; }
            .calculation-item { display: block; width: auto; margin: 0 0 8px; break-inside: auto; page-break-inside: auto; }
            .calculation-item h3 { font-size: 12px; break-after: avoid; }
            .calculation-item p { font-size: 11px; line-height: 1.5; }
            .notes-box { font-size: 11px; line-height: 1.6; }
            .footer { font-size: 10px; }
        }
    </style>
</head>
<body>
    <div class="report-actions">
        <span><strong>NUTRITION STUDIO</strong> &nbsp;·&nbsp; Offline daily report</span>
        <button class="print-button" type="button" onclick="window.print()" aria-label="Print report or save as PDF">Print / Save as PDF ↗</button>
    </div>
    <main class="container" id="report-top">
        <div class="header">
            <div class="header-top">
                <div>
                    <div class="brand-eyebrow">Nutrition Studio · Food &amp; Fitness Journal</div>
                    <h1 class="report-title">Daily Nutrition Report</h1>
                    <div class="report-subtitle">Meal records, nutrition references, and recorded trends</div>
                </div>
                <div class="report-date-box">
                    <div class="report-date-label">Report Date</div>
                    <div class="report-date-value">{{REPORT_DATE_UPPERCASE}}</div>
                </div>
            </div>
            <div class="header-client">
                <div class="client-name">{{CLIENT_NAME}}</div>
                <div class="client-meta">
                    <div class="client-meta-item">Gender: <span>{{GENDER}}</span></div>
                    <div class="client-meta-item">Age: <span>{{AGE}} yrs</span></div>
                    <div class="client-meta-item">Height: <span>{{HEIGHT_CM}} cm</span></div>
                    <div class="client-meta-item">Weight: <span>{{WEIGHT_LBS}} lbs &nbsp; ({{WEIGHT_KG}} kg)</span></div>
                    <div class="client-meta-item">Goal: <span>{{CLIENT_GOAL}}</span></div>
                    <div class="client-meta-item">Activity: <span>{{ACTIVITY_LEVEL}}</span></div>
                    <div class="client-meta-item">Est. unlogged energy: <span>{{UNLOGGED_CALORIES}} kcal</span></div>
                    {{BODY_FAT_HTML}}
                </div>
            </div>
        </div>

        <nav class="report-nav" aria-label="Report sections">
            <a href="#daily-overview">Daily overview</a><a href="#food-journal">Meals</a>
            <a href="#weight-trends">Weight trends</a><a href="#nutrition-references">References &amp; calculations</a>
            <a href="#nutrition-notes">Notes</a>
        </nav>
        <section class="section" id="daily-overview" aria-labelledby="daily-overview-title">
            <h2 class="section-title" id="daily-overview-title">Daily Nutrition Overview</h2>
            <div class="summary-grid">
<article class="summary-card energy-card {{CALS_CARD_STATUS_CLASS}}" aria-labelledby="cals-title">
                    <h3 class="sc-label" id="cals-title">Estimated energy intake</h3>
                    <dl class="comparison-grid">
                        <div class="comparison-intake"><dt>Intake</dt><dd>{{ESTIMATED_TOTAL_CALS}} <span class="comparison-unit">kcal</span></dd></div>
                        <div><dt>Reference</dt><dd>{{CALS_LOWER}} – {{CALS_UPPER}} <span class="comparison-unit">kcal</span></dd></div>
                        <div><dt>% Ref.</dt><dd>{{CALS_PERCENTAGE}}%</dd></div>
                    </dl>
                    <div class="card-status"><span class="status-caption">Status</span><span class="sc-badge">{{CALS_BADGE_TEXT}}</span></div>
                    <div class="progress-wrap" aria-hidden="true">
                        <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:{{CALS_PROGRESS_WIDTH}}%; background:{{CALS_PROGRESS_COLOR}};"></div></div>
                        <div class="progress-label"><span>0 kcal</span><span>{{CALS_TARGET}} kcal reference</span></div>
                    </div>
                    <p class="sc-sub">Logged: {{TOTAL_CALS}} kcal + estimated unlogged: {{UNLOGGED_CALORIES}} kcal. Estimated energy balance (intake − TDEE): {{ENERGY_BALANCE_SIGNED}} kcal. Percentage compares intake with the {{CALS_TARGET}} kcal reference target.</p>
                </article>
<article class="summary-card {{PRO_CARD_STATUS_CLASS}}" aria-labelledby="pro-title">
                    <h3 class="sc-label" id="pro-title">Protein</h3>
                    <dl class="comparison-grid">
                        <div class="comparison-intake"><dt>Intake</dt><dd>{{TOTAL_PRO}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>Reference</dt><dd>{{PROTEIN_TARGET_G}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>% Ref.</dt><dd>{{PRO_PERCENTAGE}}%</dd></div>
                    </dl>
                    <div class="card-status"><span class="status-caption">Status</span><span class="sc-badge">{{PRO_BADGE_TEXT}}</span></div>
                    <div class="progress-wrap" aria-hidden="true">
                        <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:{{PRO_PROGRESS_WIDTH}}%; background:{{PRO_PROGRESS_COLOR}};"></div></div>
                        <div class="progress-label"><span>0 g</span><span>{{PROTEIN_TARGET_G}} g reference</span></div>
                    </div>
                    <p class="sc-sub">Adult exercise reference: {{PROTEIN_RATIO}} g/kg. {{PRO_STATUS_DELTA_TEXT}}.</p>
                </article>
<article class="summary-card {{CARBS_CARD_STATUS_CLASS}}" aria-labelledby="carbs-title">
                    <h3 class="sc-label" id="carbs-title">Carbohydrates</h3>
                    <dl class="comparison-grid">
                        <div class="comparison-intake"><dt>Intake</dt><dd>{{TOTAL_CARBS}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>Reference</dt><dd>{{CARBS_MAX}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>% Ref.</dt><dd>{{CARBS_PERCENTAGE}}%</dd></div>
                    </dl>
                    <div class="card-status"><span class="status-caption">Status</span><span class="sc-badge">{{CARBS_BADGE_TEXT}}</span></div>
                    <div class="progress-wrap" aria-hidden="true">
                        <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:{{CARBS_PROGRESS_WIDTH}}%; background:{{CARBS_PROGRESS_COLOR}};"></div></div>
                        <div class="progress-label"><span>0 g</span><span>{{CARBS_MAX}} g reference</span></div>
                    </div>
                    <p class="sc-sub">Daily reference allocation, not a hard maximum.</p>
                </article>
<article class="summary-card {{FAT_CARD_STATUS_CLASS}}" aria-labelledby="fat-title">
                    <h3 class="sc-label" id="fat-title">Fat</h3>
                    <dl class="comparison-grid">
                        <div class="comparison-intake"><dt>Intake</dt><dd>{{TOTAL_FAT}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>Reference</dt><dd>{{FAT_MAX}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>% Ref.</dt><dd>{{FAT_PERCENTAGE}}%</dd></div>
                    </dl>
                    <div class="card-status"><span class="status-caption">Status</span><span class="sc-badge">{{FAT_BADGE_TEXT}}</span></div>
                    <div class="progress-wrap" aria-hidden="true">
                        <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:{{FAT_PROGRESS_WIDTH}}%; background:{{FAT_PROGRESS_COLOR}};"></div></div>
                        <div class="progress-label"><span>0 g</span><span>{{FAT_MAX}} g reference</span></div>
                    </div>
                    <p class="sc-sub">Daily reference allocation, not a hard maximum.</p>
                </article>
<article class="summary-card {{FIBER_CARD_STATUS_CLASS}}" aria-labelledby="fiber-title">
                    <h3 class="sc-label" id="fiber-title">Fiber</h3>
                    <dl class="comparison-grid">
                        <div class="comparison-intake"><dt>Intake</dt><dd>{{TOTAL_FIBER}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>Reference</dt><dd>{{FIBER_MAX}} <span class="comparison-unit">g</span></dd></div>
                        <div><dt>% Ref.</dt><dd>{{FIBER_PERCENTAGE}}%</dd></div>
                    </dl>
                    <div class="card-status"><span class="status-caption">Status</span><span class="sc-badge">{{FIBER_BADGE_TEXT}}</span></div>
                    <div class="progress-wrap" aria-hidden="true">
                        <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:{{FIBER_PROGRESS_WIDTH}}%; background:{{FIBER_PROGRESS_COLOR}};"></div></div>
                        <div class="progress-label"><span>0 g</span><span>{{FIBER_MAX}} g reference</span></div>
                    </div>
                    <p class="sc-sub">Reference based on estimated maintenance energy.</p>
                </article>
            </div>
            <p class="status-legend">Energy includes logged food and the estimated unlogged allowance. Macro totals use logged foods only. References are estimates, not strict limits; each card includes a text status.</p>
        </section>

        <section class="section" id="food-journal" aria-labelledby="food-journal-title">
            <h2 class="section-title" id="food-journal-title">Food Journal · Meal Breakdown</h2>
            <p class="table-scroll-hint">On small screens, swipe or scroll sideways to see all nutrients. Food names stay visible.</p>
            
            <div class="meal-block">
                <div class="meal-header">
                    <span class="meal-icon">🌅</span>
                    <h3 class="meal-label">Breakfast</h3>
                    <div class="meal-label-line"></div>
                </div>
                <div class="table-responsive" tabindex="0" role="region" aria-label="Breakfast food journal">
                    <table class="nutrient-table" aria-label="Breakfast foods and nutrients">
                        <colgroup>
                            <col style="width:37%"><col style="width:10%">
                            <col style="width:13%"><col style="width:11%">
                            <col style="width:11%"><col style="width:9%"><col style="width:9%">
                        </colgroup>
                        <thead>
                            <tr><th scope="col">Food Item</th><th scope="col">Amount</th><th scope="col">Calories (kcal)</th><th scope="col">Protein (g)</th><th scope="col">Carbs (g)</th><th scope="col">Fat (g)</th><th scope="col">Fiber (g)</th></tr>
                        </thead>
                        <tbody>
                            <!-- LOOP: {{BREAKFAST_ITEMS}} -->
                            <!-- END LOOP -->
                            <tr class="subtotal-row"><td colspan="2">🌅 Breakfast Subtotal</td><td>{{BREAKFAST_CALS_TOTAL}}</td><td>{{BREAKFAST_PRO_TOTAL}}</td><td>{{BREAKFAST_CARBS_TOTAL}}</td><td>{{BREAKFAST_FAT_TOTAL}}</td><td>{{BREAKFAST_FIBER_TOTAL}}</td></tr>
                        </tbody>
                    </table>
                </div>
            </div>

            <div class="meal-block">
                <div class="meal-header">
                    <span class="meal-icon">🥘</span>
                    <h3 class="meal-label">Lunch</h3>
                    <div class="meal-label-line"></div>
                </div>
                <div class="table-responsive" tabindex="0" role="region" aria-label="Lunch food journal">
                    <table class="nutrient-table" aria-label="Lunch foods and nutrients">
                        <colgroup>
                            <col style="width:37%"><col style="width:10%">
                            <col style="width:13%"><col style="width:11%">
                            <col style="width:11%"><col style="width:9%"><col style="width:9%">
                        </colgroup>
                        <thead>
                            <tr><th scope="col">Food Item</th><th scope="col">Amount</th><th scope="col">Calories (kcal)</th><th scope="col">Protein (g)</th><th scope="col">Carbs (g)</th><th scope="col">Fat (g)</th><th scope="col">Fiber (g)</th></tr>
                        </thead>
                        <tbody>
                            <!-- LOOP: {{LUNCH_ITEMS}} -->
                            <!-- END LOOP -->
                            <tr class="subtotal-row"><td colspan="2">🥘 Lunch Subtotal</td><td>{{LUNCH_CALS_TOTAL}}</td><td>{{LUNCH_PRO_TOTAL}}</td><td>{{LUNCH_CARBS_TOTAL}}</td><td>{{LUNCH_FAT_TOTAL}}</td><td>{{LUNCH_FIBER_TOTAL}}</td></tr>
                        </tbody>
                    </table>
                </div>
            </div>

            <div class="meal-block">
                <div class="meal-header">
                    <span class="meal-icon">🌙</span>
                    <h3 class="meal-label">Dinner</h3>
                    <div class="meal-label-line"></div>
                </div>
                <div class="table-responsive" tabindex="0" role="region" aria-label="Dinner food journal">
                    <table class="nutrient-table" aria-label="Dinner foods and nutrients">
                        <colgroup>
                            <col style="width:37%"><col style="width:10%">
                            <col style="width:13%"><col style="width:11%">
                            <col style="width:11%"><col style="width:9%"><col style="width:9%">
                        </colgroup>
                        <thead>
                            <tr><th scope="col">Food Item</th><th scope="col">Amount</th><th scope="col">Calories (kcal)</th><th scope="col">Protein (g)</th><th scope="col">Carbs (g)</th><th scope="col">Fat (g)</th><th scope="col">Fiber (g)</th></tr>
                        </thead>
                        <tbody>
                            <!-- LOOP: {{DINNER_ITEMS}} -->
                            <!-- END LOOP -->
                            <tr class="subtotal-row"><td colspan="2">🌙 Dinner Subtotal</td><td>{{DINNER_CALS_TOTAL}}</td><td>{{DINNER_PRO_TOTAL}}</td><td>{{DINNER_CARBS_TOTAL}}</td><td>{{DINNER_FAT_TOTAL}}</td><td>{{DINNER_FIBER_TOTAL}}</td></tr>
                        </tbody>
                    </table>
                </div>
            </div>

            <div class="table-responsive grand-total-table" tabindex="0" role="region" aria-label="Logged meal totals">
                <table class="nutrient-table">
                    <colgroup>
                        <col style="width:37%"><col style="width:10%">
                        <col style="width:13%"><col style="width:11%">
                        <col style="width:11%"><col style="width:9%"><col style="width:9%">
                    </colgroup>
                    <thead>
                        <tr style="background: var(--accent-blue);">
                            <th colspan="2" class="grand-total-title">📊 LOGGED MEAL TOTAL</th>
                            <th scope="col">{{TOTAL_CALS}}</th><th scope="col">{{TOTAL_PRO}}</th><th scope="col">{{TOTAL_CARBS}}</th><th scope="col">{{TOTAL_FAT}}</th><th scope="col">{{TOTAL_FIBER}}</th>
                        </tr>
                    </thead>
                </table>
            </div>
        </section>

        <section class="section" id="weight-trends" aria-labelledby="weight-trends-title">
            <h2 class="section-title" id="weight-trends-title">Recorded Weight Trends</h2>
            <div class="trend-grid">
                <div class="trend-card">
                    <div class="trend-card-icon">📉</div>
                    <div class="trend-card-info">
                        <div class="tc-label">Recent 7-Day Recorded Average</div>
                        <div class="tc-value">{{MOVING_AVG_WEIGHT_LBS}} lbs <span style="font-size:12px; font-weight:500; color:var(--text-muted);">({{MOVING_AVG_WEIGHT_KG}} kg)</span></div>
                        <div class="tc-delta {{MOVING_AVG_CLASS}}">{{MOVING_AVG_ARROW}} {{WEIGHT_TREND_DESCRIPTION}}</div>
                    </div>
                </div>
                <div class="trend-card">
                    <div class="trend-card-icon">⚖️</div>
                    <div class="trend-card-info">
                        <div class="tc-label">Observed Week-to-Week Difference</div>
                        <div class="tc-value">{{WEEKLY_WEIGHT_DELTA_LBS}} lbs <span style="font-size:12px; font-weight:500; color:var(--text-muted);">({{WEEKLY_WEIGHT_DELTA}} kg)</span></div>
                        <div class="tc-delta {{WEIGHT_DELTA_CLASS}}">{{WEIGHT_DELTA_STATUS}}</div>
                    </div>
                </div>
                <div class="trend-card">
                    <div class="trend-card-icon">💪</div>
                    <div class="trend-card-info">
                        <div class="tc-label">Reading Coverage</div>
                        <div class="tc-value">{{TREND_COVERAGE}}</div>
                        <div class="tc-delta text-muted">No muscle or body-fat changes are inferred from weight.</div>
                    </div>
                </div>
            </div>
            <p class="metric-footnote">Recorded-weight averages use dated observations only. Future weights, muscle changes, and outcome dates are not predicted.</p>
        </section>

        <section class="section" id="nutrition-references" aria-labelledby="nutrition-references-title">
            <h2 class="section-title" id="nutrition-references-title">Nutrition References &amp; Calculations</h2>
            <div class="metrics-grid">
                <article class="metric-card"><h3 class="metric-label">Basal metabolic rate (BMR)</h3><div class="metric-value">{{BMR_VALUE}} <span class="metric-unit">kcal/day</span></div></article>
                <article class="metric-card"><h3 class="metric-label">Estimated expenditure (TDEE)</h3><div class="metric-value">{{TDEE_VALUE}} <span class="metric-unit">kcal/day</span></div></article>
            </div>
            <p class="metric-footnote">BMR and TDEE are estimates. Detailed formulas and the adult exercise protein reference are available below.</p>
<details class="calculation-panel" id="calculation-breakdown">
                <summary>
                    <span class="calculation-chevron" aria-hidden="true"></span>
                    <span class="calculation-headings">
                        <span class="calculation-title">Calculation Breakdown</span>
                        <span class="calculation-subtitle">Step-by-step formulas and profile-specific estimates · Same as the app's Calculation Breakdown pop-up</span>
                    </span>
                    <span class="calculation-toggle" aria-hidden="true">
                        <span class="show-when-closed">Show details</span>
                        <span class="show-when-open">Hide details</span>
                    </span>
                </summary>
                <div class="calculation-body">
                    <p class="calculation-intro">Calculated using the selected profile and journal values when this report was generated. Estimates are informational and do not change when the HTML file is reopened.</p>
                    <div class="calculation-grid">{{CALCULATION_BREAKDOWN_HTML}}</div>
<div class="metric-footnote">
                ¹ BMR via {{BMR_FORMULA_NAME}}: {{BMR_FORMULA_MATH}} = {{BMR_VALUE}} kcal.<br>
                ² Adult exercise protein reference: {{WEIGHT_KG}} kg × {{PROTEIN_RATIO}} g/kg = {{PROTEIN_TARGET_G}} g (not an exact requirement).<br>
                ³ TDEE and unlogged energy are estimates. Recorded-weight averages only use dated observations; no future weights, muscle changes, or outcome dates are predicted.
            </div>
                </div>
            </details>
            <!-- Separate print layout avoids native disclosure fragmentation across pages.
                 Both views use the identical generated text from the calculation engine. -->
            <div class="calculation-print-only">
                <h3 class="calculation-print-title">Calculation Breakdown</h3>
                <p class="calculation-intro">Profile-based calculation explanations at report generation time.</p>
                <div class="calculation-grid">{{CALCULATION_BREAKDOWN_HTML}}</div>
<div class="metric-footnote">
                ¹ BMR via {{BMR_FORMULA_NAME}}: {{BMR_FORMULA_MATH}} = {{BMR_VALUE}} kcal.<br>
                ² Adult exercise protein reference: {{WEIGHT_KG}} kg × {{PROTEIN_RATIO}} g/kg = {{PROTEIN_TARGET_G}} g (not an exact requirement).<br>
                ³ TDEE and unlogged energy are estimates. Recorded-weight averages only use dated observations; no future weights, muscle changes, or outcome dates are predicted.
            </div>
            </div>
        </section>

        <section class="section" id="nutrition-notes" aria-labelledby="nutrition-notes-title">
            <h2 class="section-title" id="nutrition-notes-title">Nutrition Notes &amp; Interpretation</h2>
            <div class="notes-box"><ol class="notes-list"><li><strong>1. Intake Accounting:</strong> Recorded meals contribute {{TOTAL_CALS}} kcal. Estimated unlogged food energy adds {{UNLOGGED_CALORIES}} kcal, giving an estimated total intake of {{ESTIMATED_TOTAL_CALS}} kcal. Estimated energy balance is <strong>{{ENERGY_BALANCE_SIGNED}} kcal</strong> (intake − TDEE). {{NOTES_CALORIC_SUMMARY_TEXT}}</li>
<li><strong>2. Protein Consistency:</strong> <em>{{NOTES_PROTEIN_STATUS_TEXT}}.</em> {{NOTES_PROTEIN_SENTENCE}}</li>
<li><strong>3. Carbohydrates &amp; Fat:</strong> {{CARBS_FAT_STATUS_TEXT}}. {{NOTES_CARBS_FAT_RECOMMENDATION}}</li>
<li><strong>4. Dietary Fiber:</strong> Logged fiber: {{TOTAL_FIBER}} g (<em>{{FIBER_STATUS_TEXT}}</em>). {{NOTES_FIBER_RECOMMENDATION}}</li>
<li><strong>5. Recorded Weight Trends:</strong> {{NOTES_TREND_CONTEXT}}</li>
<li><strong>6. Interpretation Limits:</strong> The report cannot identify fat or muscle changes from weight and protein alone. Single-day energy estimates cannot establish long-term trends or a precise future weight. Nutrition targets are adult planning references and not medical advice.</li></ol></div>
        </section>

        <div class="footer">
            <strong>Nutrition Studio · Daily Nutrition Report</strong><br>
            Selected log date: {{REPORT_DATE_UPPERCASE}} &nbsp;·&nbsp; Generated: {{REPORT_GENERATED_AT}}<br>
            Informational report only. Logged foods, body measurements, targets, and expenditure estimates may contain uncertainty and are not medical advice.
            <span class="footer-developer">{{DEVELOPER_CREDIT}}</span>
        </div>
    </main>
</body>
</html>"""

def render_calculation_breakdown_html(sections):
    """Render the very same breakdown used by the Tk pop-up as safe HTML.

    This function formats explanatory strings only; numerical calculations remain
    exclusively in calculation_breakdown_sections(), shared by the UI and report.
    """
    cards = []
    for title, explanation in sections:
        cards.append(
            '<div class="calculation-item">'
            f'<h3>{html_lib.escape(str(title), quote=True)}</h3>'
            f'<p>{html_lib.escape(str(explanation), quote=True)}</p>'
            '</div>'
        )
    return '\n'.join(cards)


@dataclass
class ReportData:
    """Values captured from the journal; rendering never reads Tk widgets."""
    client_name: str
    date: str
    profile: dict
    dark_mode: bool
    logged_totals: dict
    target_macros: dict
    bmr: str
    base_tdee: float
    cals_lower: float
    cals_upper: float
    fat_lower_limit: float
    fat_upper_limit: float
    daily_profiles: dict
    meals: dict
    meal_totals: dict
    bmr_formula_name: str = "Mifflin-St Jeor"
    bmr_formula_math: str = ""


class InvalidReportEnergy(ValueError):
    """Energy estimates cannot be reconciled for this report."""


def render_html_report(data, *, generated_at=None):
    client_name = data.client_name
    def format_val(val, decimals=1): 
        if str(val).replace('.', '', 1).isdigit():
            return f"{float(val):,.{decimals}f}"
        return str(val)

    html = REPORT_TEMPLATE
    # Reuse the exact function displayed by the main UI calculation pop-up.
    # Avoid copying formulas into the report template: one calculation source.
    calculation_sections = calculation_breakdown_sections(
        weight_lbs=data.profile["weight"],
        height_cm=data.profile["height"],
        age=data.profile["age"],
        gender=data.profile["gender"],
        activity=data.profile["activity"].strip(),
        goal=data.profile["goal"].strip(),
        body_fat_percent=data.profile["bf"].strip(),
        logged_kcal=data.logged_totals["cals"],
        unlogged_kcal=data.profile["unlogged"],
    )
    html = html.replace("{{CALCULATION_BREAKDOWN_HTML}}",
                        render_calculation_breakdown_html(calculation_sections))
    # Capture appearance at creation time: reports work offline and do not
    # depend on future UI theme changes. Printing always uses a light palette.
    report_theme_class = "theme-dark" if data.dark_mode else "theme-light"
    report_generated_at = (generated_at or datetime.datetime.now()).strftime("%d %b %Y, %I:%M %p")
    report_date = data.date

    try: 
        date_compact = datetime.datetime.strptime(report_date, "%d%b%Y").strftime("%Y%m%d")
    except ValueError: 
        date_compact = report_date

    try: 
        current_date_obj = datetime.datetime.strptime(report_date, "%d%b%Y")
    except ValueError: 
        current_date_obj = datetime.datetime.now()

    weight_kg = float(data.profile["weight"] or 0) / LBS_TO_KG_RATIO
    logged_cals_consumed = float(data.logged_totals["cals"])
    try:
        unlogged_cals = float(data.profile["unlogged"] or 0)
        energy = reconcile_report_energy(logged_cals_consumed, unlogged_cals, data.base_tdee)
    except (ValueError, TypeError) as exc:
        raise InvalidReportEnergy(str(exc)) from exc
    total_cals_consumed = energy["intake"]
    energy_balance_signed = energy["balance"]

    history = []
    for (d_str, p_name), dp in data.daily_profiles.items():
        if p_name == client_name and dp.get("weight_recorded", False):
            try: 
                dp_date = datetime.datetime.strptime(d_str, "%d%b%Y")
                dp_weight = float(dp.get("weight", 0)) / LBS_TO_KG_RATIO
                if dp_weight > 0: 
                    history.append((dp_date, dp_weight))
            except (ValueError, TypeError):
                continue

    history.sort(key=lambda x: x[0])
    weight_data = summarize_recorded_weight(history, current_date_obj)
    recent_n = weight_data["recent_count"]
    previous_n = weight_data["previous_count"]
    avg_7d = weight_data["recent_avg_kg"]
    weekly_delta = weight_data["weekly_delta_kg"]

    if avg_7d is None:
        recent_lbs, recent_kg = "—", "—"
        mov_desc = "No explicitly recorded weights in this 7-day window"
    else:
        recent_lbs = f"{avg_7d * LBS_TO_KG_RATIO:,.1f}"
        recent_kg = f"{avg_7d:,.1f}"
        mov_desc = f"Average of {recent_n} recorded reading(s)"
    mov_arrow, mov_class = "", "text-muted"
    trend_coverage = f"{recent_n} recent / {previous_n} prior"
    if weekly_delta is None:
        delta_lbs, delta_kg = "—", "—"
        wd_status = "Insufficient data: ≥2 readings in each 7-day window"
    else:
        delta_lbs = f"{weekly_delta * LBS_TO_KG_RATIO:+.2f}"
        delta_kg = f"{weekly_delta:+.2f}"
        wd_status = "Measured averages differ; fluctuations are normal"
    wd_class = "text-muted"
    if weekly_delta is None:
        trend_context = (f"{recent_n} current-week and {previous_n} prior-week reading(s) are available. "
                         "At least two readings in each 7-day window are needed for a comparison; "
                         "no weekly change is inferred from daily calorie estimates. "
                         "Copied profile weights and legacy snapshots without a measurement marker are excluded.")
    else:
        trend_context = (f"The recorded 7-day averages differ by {weekly_delta:+.2f} kg "
                         "(current window minus prior window). These are recorded weight "
                         "observations, not a direct measure of body fat or muscle.")
    goal = data.profile["goal"].strip()
    total_pro_consumed = float(data.logged_totals["pro"] or 0)
    pro_target = data.target_macros.get("pro", 0)
    pro_pct = (total_pro_consumed / pro_target * 100) if pro_target > 0 else 0

    if energy_balance_signed < -50:
        cals_summary = ("Estimated intake is below estimated TDEE for this day; "
                        "this does not establish a long-term energy balance.")
    elif energy_balance_signed > 50:
        cals_summary = ("Estimated intake is above estimated TDEE for this day; "
                        "this does not establish a long-term energy balance.")
    else:
        cals_summary = ("Estimated intake is close to estimated TDEE for this day; "
                        "the comparison is not a measured balance.")

    if pro_pct >= 100:
        pro_status = "Reference protein target reached"
        pro_sentence = (f"Logged protein is {total_pro_consumed:.1f} g against a selected adult "
                        f"exercise reference of {pro_target:.1f} g. Individual needs vary; "
                        "the number alone does not guarantee body-composition outcomes.")
    else:
        pro_status = "Below selected protein reference"
        pro_sentence = (f"Logged protein is {total_pro_consumed:.1f} g against a selected adult "
                        f"reference of {pro_target:.1f} g. It is a planning reference, "
                        "not a diagnosis of deficiency.")

    carb_pct = (float(data.logged_totals["carbs"]) / data.target_macros['carbs'] * 100
                if data.target_macros['carbs'] > 0 else 0)
    total_fat_consumed = float(data.logged_totals["fat"])
    carb_status_text = ("Near reference" if 90 <= carb_pct <= 110 else
                        "Below reference" if carb_pct < 90 else "Above reference")
    fat_status_text = ("Within suggested range" if data.fat_lower_limit <= total_fat_consumed <= data.fat_upper_limit else
                       "Below suggested range" if total_fat_consumed < data.fat_lower_limit else "Above suggested range")

    carbs_fat_status = f"Carbohydrates are <em>{carb_status_text}</em> and Fats are <em>{fat_status_text}</em>"

    cf_rec = ("These are reference allocations, not strict upper or lower limits. "
              "Consider overall food quality, energy availability and individual needs; "
              "the program cannot diagnose nutrient deficiency from these totals.")

    fiber_pct = (float(data.logged_totals["fib"]) / data.target_macros['fib'] * 100
                 if data.target_macros['fib'] > 0 else 0)
    if fiber_pct >= 100:
        fiber_status = "Reference met"
        fib_rec = "A range of fiber-containing foods supports a varied, balanced dietary pattern."
    else:
        fiber_status = "Below reference"
        fib_rec = "Fiber is compared with a general energy-based reference; individual requirements may vary."

    pro_delta_text = "Sufficient"
    if pro_pct < 100:
        pro_delta_text = f"{abs(pro_target - total_pro_consumed):,.1f}g left"

    bf_str = data.profile["bf"].strip()
    try:
        bf_val = float(bf_str)
    except ValueError:
        bf_val = 0.0

    bf_html = f'<div class="client-meta-item">Body Fat: <span>{bf_val}%</span></div>' if bf_val > 0 else ""

    esc = lambda value: html_lib.escape(str(value), quote=True)
    replacements = {
        "{{DEVELOPER_CREDIT}}": esc(DEVELOPER_CREDIT),
        "{{REPORT_THEME_CLASS}}": report_theme_class,
        "{{REPORT_GENERATED_AT}}": esc(report_generated_at),
        "{{CLIENT_NAME}}": esc(client_name), 
        "{{CLIENT_NAME_NOSPACES}}": esc(client_name.replace(" ", "_")), 
        "{{REPORT_DATE}}": esc(report_date), 
        "{{REPORT_DATE_UPPERCASE}}": esc(report_date.upper()), 
        "{{REPORT_DATE_COMPACT}}": date_compact,
        "{{GENDER}}": esc(data.profile["gender"]), 
        "{{AGE}}": esc(data.profile["age"]), 
        "{{HEIGHT_CM}}": format_val(data.profile["height"], 0), 
        "{{WEIGHT_LBS}}": format_val(data.profile["weight"], 1), 
        "{{WEIGHT_KG}}": format_val(weight_kg, 1), 
        "{{ACTIVITY_LEVEL}}": esc(data.profile["activity"].split(" ")[0]), 
        "{{CLIENT_GOAL}}": esc(goal or "Maintain"),
        "{{UNLOGGED_CALORIES}}": format_val(unlogged_cals, 0),
        "{{ESTIMATED_TOTAL_CALS}}": format_val(total_cals_consumed, 0),
        "{{BODY_FAT_HTML}}": bf_html,
        "{{BMR_VALUE}}": format_val(data.bmr, 0), 
        "{{BMR_FORMULA_NAME}}": data.bmr_formula_name,
        "{{BMR_FORMULA_MATH}}": data.bmr_formula_math,
        "{{PROTEIN_TARGET_G}}": format_val(data.target_macros['pro'], 1), 
        "{{PROTEIN_RATIO}}": "1.8", 
        "{{MOVING_AVG_WEIGHT_KG}}": recent_kg,
        "{{MOVING_AVG_WEIGHT_LBS}}": recent_lbs,
        "{{MOVING_AVG_CLASS}}": mov_class,
        "{{MOVING_AVG_ARROW}}": mov_arrow,
        "{{WEIGHT_TREND_DESCRIPTION}}": mov_desc,
        "{{WEEKLY_WEIGHT_DELTA}}": delta_kg,
        "{{WEEKLY_WEIGHT_DELTA_LBS}}": delta_lbs,
        "{{WEIGHT_DELTA_CLASS}}": wd_class,
        "{{WEIGHT_DELTA_STATUS}}": wd_status,
        "{{TOTAL_CALS}}": format_val(data.logged_totals["cals"], 0), 
        "{{CALS_TARGET}}": format_val(data.target_macros.get("cals", 0), 0),
        "{{TOTAL_PRO}}": format_val(data.logged_totals["pro"], 1), 
        "{{TOTAL_CARBS}}": format_val(data.logged_totals["carbs"], 1), 
        "{{TOTAL_FAT}}": format_val(data.logged_totals["fat"], 1), 
        "{{TOTAL_FIBER}}": format_val(data.logged_totals["fib"], 1),
        "{{TDEE_VALUE}}": format_val(data.base_tdee, 0),
        "{{ENERGY_BALANCE_SIGNED}}": f"{energy_balance_signed:+,.0f}",
        "{{TREND_COVERAGE}}": trend_coverage, 
        "{{CALS_LOWER}}": format_val(data.cals_lower, 0), 
        "{{CALS_UPPER}}": format_val(data.cals_upper, 0),
        "{{CARBS_MAX}}": format_val(data.target_macros['carbs'], 0), 
        "{{FAT_MAX}}": format_val(data.target_macros['fat'], 0), 
        "{{FIBER_MAX}}": format_val(data.target_macros['fib'], 0),
        "{{NOTES_CALORIC_SUMMARY_TEXT}}": cals_summary,
        "{{NOTES_PROTEIN_STATUS_TEXT}}": pro_status,
        "{{NOTES_PROTEIN_SENTENCE}}": pro_sentence,
        "{{CARBS_FAT_STATUS_TEXT}}": carbs_fat_status,
        "{{NOTES_CARBS_FAT_RECOMMENDATION}}": cf_rec,
        "{{FIBER_STATUS_TEXT}}": fiber_status,
        "{{NOTES_FIBER_RECOMMENDATION}}": fib_rec,
        "{{PRO_STATUS_DELTA_TEXT}}": pro_delta_text,
        "{{NOTES_TREND_CONTEXT}}": trend_context,
    }

    for key, value in replacements.items(): 
        html = html.replace(key, value)

    for macro_key in MACROS:
        prefix = "FIBER" if macro_key == "fib" else macro_key.upper()
        cons_val = (total_cals_consumed if macro_key == "cals"
                    else float(data.logged_totals[macro_key]))

        target = data.target_macros[macro_key]
        dynamic_pct = (cons_val / target * 100) if target > 0 else 0

        decimals = 1 if macro_key == "pro" else 0
        formatted_pct = format_val(dynamic_pct, decimals)
        progress_width = f"{max(0, min(dynamic_pct, 100)):.0f}"

        status_text = macro_reference_status(macro_key, dynamic_pct, cons_val,
            cals_lower=data.cals_lower, cals_upper=data.cals_upper,
            fat_lower_limit=data.fat_lower_limit, fat_upper_limit=data.fat_upper_limit)

        if "✅" in status_text:
            status_class, bg_color = "card-green", "#27ae60"
        elif "⚠️" in status_text:
            status_class, bg_color = "card-yellow", "#f39c12"
        elif "❌" in status_text:
            status_class, bg_color = "card-red", "#e74c3c"
        else:
            status_class, bg_color = "card-info", "#087ea4"

        html = html.replace(f"{{{{{prefix}_PERCENTAGE}}}}", formatted_pct)
        html = html.replace(f"{{{{{prefix}_PROGRESS_WIDTH}}}}", progress_width)
        html = html.replace(f"{{{{{prefix}_CARD_STATUS_CLASS}}}}", status_class)
        html = html.replace(f"{{{{{prefix}_PROGRESS_COLOR}}}}", bg_color)
        html = html.replace(f"{{{{{prefix}_BADGE_TEXT}}}}", status_text)

    meal_templates = [
        ("Breakfast", "BREAKFAST_ITEMS"), 
        ("Lunch", "LUNCH_ITEMS"), 
        ("Dinner", "DINNER_ITEMS")
    ]

    for meal_name, template_key in meal_templates:
        rows_html = ""
        for row in data.meals[meal_name]:
            food_val = row["food"].strip()
            amount_val = row["amount"].strip()

            if food_val not in ["", "--"] and amount_val:
                unit = row["unit"]

                rows_html += f'<tr><th scope="row" class="food-name">{esc(food_val)}</th>'
                rows_html += f'<td>{esc(amount_val)}{esc(unit)}</td>'
                rows_html += f'<td>{format_val(row["cals"], 0)}</td>'
                rows_html += f'<td>{format_val(row["pro"], 1)}</td>'
                rows_html += f'<td>{format_val(row["carbs"], 1)}</td>'
                rows_html += f'<td>{format_val(row["fat"], 1)}</td>'
                rows_html += f'<td>{format_val(row["fib"], 1)}</td></tr>\n'

        if not rows_html:
            rows_html = '<tr><td colspan="7" class="empty-meal">No foods logged</td></tr>'

        pattern = f"<!-- LOOP: {{{{{template_key}}}}} -->.*?<!-- END LOOP -->"
        html = re.sub(pattern, lambda _match: rows_html, html, flags=re.DOTALL)

        for macro_key in MACROS: 
            prefix = 'FIBER' if macro_key == 'fib' else macro_key.upper()
            token = f"{{{{{meal_name.upper()}_{prefix}_TOTAL}}}}"

            decimals = 0 if macro_key == "cals" else 1
            formatted_total = format_val(data.meal_totals[meal_name][macro_key], decimals)
            html = html.replace(token, formatted_total)

    unresolved_tokens = sorted(set(re.findall(r"\{\{[A-Z0-9_]+\}\}", html)))
    if unresolved_tokens:
        raise ValueError("The report template contains unresolved fields:\n" + ", ".join(unresolved_tokens))


    return html
