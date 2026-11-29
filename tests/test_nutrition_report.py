"""HTML report structure and opt-in native Chrome layout/print checks."""
import base64
import json
import os
import re
import signal
import select
import subprocess
import time
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import nutrition_studio.app as nutrition
import tests.test_nutrition_app as test_support

CHROME = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


class ChromePipe:
    """Minimal local DevTools pipe client; no network or browser packages."""
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.buffer = b''
        self.sequence = 0

    def command(self, method, params=None, session=None):
        self.sequence += 1
        message = {'id': self.sequence, 'method': method, 'params': params or {}}
        if session:
            message['sessionId'] = session
        payload = json.dumps(message).encode() + b'\0'
        while payload:
            payload = payload[os.write(self.writer, payload):]
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            while b'\0' in self.buffer:
                frame, self.buffer = self.buffer.split(b'\0', 1)
                result = json.loads(frame)
                if result.get('id') == self.sequence:
                    if 'error' in result:
                        raise RuntimeError(result['error'])
                    return result.get('result', {})
            ready, _, _ = select.select([self.reader], [], [], max(0, deadline - time.monotonic()))
            if ready:
                chunk = os.read(self.reader, 65536)
                if not chunk:
                    raise RuntimeError('Chrome closed its DevTools pipe')
                self.buffer += chunk
        raise TimeoutError(f'Chrome did not respond to {method}')

LAYOUT_CHECKS = r"""
<script>
window.addEventListener('load', () => {
    const grid = document.querySelector('.summary-grid');
    const cards = [...grid.querySelectorAll('.summary-card')];
    const macros = cards.slice(1).map(card => ({width: card.getBoundingClientRect().width,
                                               height: card.getBoundingClientRect().height}));
    const region = document.querySelector('.meal-block .table-responsive');
    region.scrollLeft = 160;
    const food = region.querySelector('tbody th.food-name');
    const result = {
        width: innerWidth,
        overflow: document.documentElement.scrollWidth > innerWidth,
        sections: [...document.querySelectorAll('main > section')].map(section => section.id),
        linksResolve: [...document.querySelectorAll('.report-nav a')].every(link => document.querySelector(link.getAttribute('href'))),
        fields: cards.map(card => [...card.querySelectorAll('dt')].map(label => label.textContent)),
        energyWidth: cards[0].getBoundingClientRect().width,
        overviewHeight: document.querySelector('#daily-overview').getBoundingClientRect().height,
        energyHeight: cards[0].getBoundingClientRect().height,
        cardContentFits: cards.every(card => [...card.querySelectorAll('h3, dl, .card-status, .progress-wrap, .sc-sub')]
            .every(item => item.getBoundingClientRect().left >= card.getBoundingClientRect().left &&
                           item.getBoundingClientRect().right <= card.getBoundingClientRect().right)),
        gridWidth: grid.getBoundingClientRect().width,
        macros,
        hint: getComputedStyle(document.querySelector('.table-scroll-hint')).display,
        foodPinned: Math.abs(food.getBoundingClientRect().left - region.getBoundingClientRect().left) < 3,
        tableScrolled: region.scrollLeft > 0,
        foodFits: food.scrollWidth <= food.clientWidth + 1,
        emptyMeals: document.querySelectorAll('.empty-meal').length,
        percentages: cards.map(card => parseFloat(card.querySelector('dl > div:last-child dd').textContent)),
        bars: cards.map(card => parseFloat(card.querySelector('.progress-bar-fill').style.width)),
        goalBeforeOverview: !!document.querySelector('.body-fat-goal-panel') &&
            !!(document.querySelector('.body-fat-goal-panel').compareDocumentPosition(document.querySelector('#daily-overview')) & Node.DOCUMENT_POSITION_FOLLOWING),
        goalTextFits: [...document.querySelectorAll('.body-fat-goal-grid dd')]
            .every(item => item.scrollWidth <= item.clientWidth + 1),
    };
    // Apply the report's print rules to inspect their computed styles, then
    // remove the inspection overrides before screenshots and actual PDF output.
    const rules = [...document.querySelector('style').sheet.cssRules];
    const overrides = document.createElement('style');
    overrides.textContent = rules.filter(rule => rule.type === CSSRule.MEDIA_RULE && rule.conditionText === 'print')
        .map(rule => [...rule.cssRules].map(item => item.cssText).join('\n')).join('\n');
    document.head.appendChild(overrides);
    result.printCalculationVisible = getComputedStyle(document.querySelector('.calculation-print-only')).display !== 'none';
    result.printDisclosureHidden = getComputedStyle(document.querySelector('.calculation-panel')).display === 'none';
    result.printFormulaSize = parseFloat(getComputedStyle(document.querySelector('.calculation-item p')).fontSize);
    result.printMealSplit = getComputedStyle(document.querySelector('.meal-block')).breakInside;
    result.printHeadersRepeat = getComputedStyle(document.querySelector('thead')).display;
    result.printFoodPosition = getComputedStyle(food).position;
    overrides.remove();
    const output = document.createElement('pre');
    output.id = 'layout-checks';
    output.style.display = 'none';
    output.textContent = JSON.stringify(result);
    document.body.appendChild(output);
});
</script>
"""


class ReportFixture:
    def setUp(self):
        self.case = test_support.NutritionRegressionTests('test_generated_report_includes_developer_credit_in_both_themes')
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.case.prepare_report()

    def report(self, dark=False, long_meal=False):
        app = self.case.app
        app._dark_mode = dark
        name = 'VeryLongFoodName' * 22
        app.food_db[name] = deepcopy(app.food_db['Example food'])
        row = app.row_data['Breakfast'][0]
        row['_on_edit']()
        row['food'].set(name)
        row['amount'].set('1500')
        row['_on_add'](persist=False)
        if long_meal:
            app._is_loading = True
            for _ in range(55):
                app.add_populated_row('Breakfast', name, '100')
            app._is_loading = False
            app.update_all_totals()
        with patch('nutrition_studio.app.client_report_directory', return_value=Path(self.case.temp.name)):
            app.generate_report()
        return next(Path(self.case.temp.name).glob('*_Report.html')).read_text(encoding='utf-8')

class ReportStructureTests(ReportFixture, unittest.TestCase):
    def test_report_order_navigation_and_complete_data_in_both_themes(self):
        for dark in (False, True):
            with self.subTest(dark=dark):
                report = self.report(dark)
                self.assertEqual(re.findall(r'<section class="section" id="([^"]+)"', report),
                    ['daily-overview', 'food-journal', 'weight-trends', 'nutrition-references', 'nutrition-notes'])
                for target in re.findall(r'<a href="#([^"]+)"', report):
                    self.assertIn(f'id="{target}"', report)
                self.assertEqual(report.count('<dt>Intake</dt>'), 5)
                self.assertEqual(report.count('<dt>Reference</dt>'), 5)
                self.assertEqual(report.count('<dt>% Target</dt>'), 5)
                self.assertEqual(report.count('class="empty-meal">No foods logged'), 2)
                self.assertEqual(report.count('class="calculation-grid">'), 2)
                self.assertIn('Basal metabolic rate (BMR)', report)
                self.assertIn('Estimated expenditure (TDEE)', report)
                self.assertIn('No muscle or body-fat changes are inferred', report)
                self.assertIn(nutrition.DEVELOPER_CREDIT, report)
                self.assertIn('<h1 class="report-title">', report)
                self.assertIn('<th scope="row" class="food-name">', report)
                self.assertNotIn('{{', report)


@unittest.skipUnless(os.environ.get('NUTRITION_BROWSER_TESTS') == '1' and CHROME.exists(),
                     'Requires an explicitly enabled local Chrome renderer')
class ChromeReportLayoutTests(ReportFixture, unittest.TestCase):
    def test_body_fat_goal_panel_on_phone_desktop_and_print(self):
        from nutrition_studio.domain.calculations import compute_adult_nutrition_targets
        from nutrition_studio.exports.report import render_html_report
        app = self.case.app
        app.prof_target_bf.set('13')
        app.prof_bf.set('21.6')
        app.prof_goal.set('Lose Weight')
        result = compute_adult_nutrition_targets(weight_lbs=app.prof_weight.get(), height_cm=app.prof_height.get(),
            age=app.prof_age.get(), gender=app.prof_gender.get(), activity=app.prof_activity.get(),
            goal='Lose Weight', body_fat_percent=21.6)
        app.base_tdee, app.target_macros = result['tdee'], result['macros']
        app.cals_lower, app.cals_upper = result['calorie_lower'], result['calorie_upper']
        app.fat_lower_limit, app.fat_upper_limit = result['fat_lower'], result['fat_upper']
        for dark in (False, True):
            app._dark_mode = dark
            report = render_html_report(app._html_report_data())
            for width in (390, 1440):
                with self.subTest(dark=dark, width=width):
                    info, _ = self.render(report, width, f'body_goal_{dark}_{width}', pdf=width == 1440)
                    self.assertFalse(info['overflow'])
                    self.assertTrue(info['goalBeforeOverview'])
                    self.assertTrue(info['goalTextFits'])

    def render(self, report, width, label, pdf=False):
        directory = Path(self.case.temp.name)
        page = directory / f'{label}.html'
        page.write_text(report.replace('</body>', LAYOUT_CHECKS + '</body>'), encoding='utf-8')
        dom = directory / f'{label}.dom'
        image = directory / f'{label}.png'
        pdf_path = directory / f'{label}.pdf'
        command = [str(CHROME), '--headless', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
                   '--disable-background-networking', '--disable-component-update', '--disable-background-mode',
                   '--force-device-scale-factor=1', f'--user-data-dir={directory / (label + "_profile")}',
                   '--remote-debugging-pipe', 'about:blank']
        chrome_input, writer = os.pipe()
        reader, chrome_output = os.pipe()

        def connect_pipes():
            os.dup2(chrome_input, 3)
            os.dup2(chrome_output, 4)

        with dom.open('w') as output, (directory / f'{label}.log').open('w') as errors:
            process = subprocess.Popen(command, stdout=output, stderr=errors, start_new_session=True,
                preexec_fn=connect_pipes, pass_fds=tuple(set((3, 4, chrome_input, chrome_output))))
            os.close(chrome_input)
            os.close(chrome_output)
            try:
                client = ChromePipe(reader, writer)
                target = client.command('Target.createTarget', {'url': 'about:blank'})['targetId']
                session = client.command('Target.attachToTarget', {'targetId': target, 'flatten': True})['sessionId']
                client.command('Page.enable', session=session)
                client.command('Emulation.setDeviceMetricsOverride',
                    {'width': width, 'height': 1200, 'deviceScaleFactor': 1, 'mobile': width < 570}, session)
                client.command('Page.navigate', {'url': page.as_uri()}, session)
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    result = client.command('Runtime.evaluate', {'expression':
                        'document.getElementById("layout-checks")?.textContent', 'returnByValue': True}, session)
                    value = result.get('result', {}).get('value')
                    if value:
                        break
                    time.sleep(.05)
                else:
                    self.fail('Chrome did not complete the layout inspection')
                screenshot = client.command('Page.captureScreenshot', {'format': 'png'}, session)
                image.write_bytes(base64.b64decode(screenshot['data']))
                if pdf:
                    printed = client.command('Page.printToPDF', {'landscape': True,
                        'preferCSSPageSize': True, 'printBackground': True, 'displayHeaderFooter': False}, session)
                    pdf_path.write_bytes(base64.b64decode(printed['data']))
                output.write(value)
            finally:
                # Only the isolated browser's process group is terminated.
                try: os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError: pass
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5)
                os.close(reader)
                os.close(writer)
        self.assertTrue(image.is_file())
        preview = os.environ.get('NUTRITION_REPORT_PREVIEW_DIR')
        if preview:
            target = Path(preview)
            target.mkdir(parents=True, exist_ok=True)
            for asset in (image, pdf_path, dom):
                if asset.exists(): (target / asset.name).write_bytes(asset.read_bytes())
        return json.loads(value), pdf_path

    def test_desktop_and_phone_layout_in_both_themes(self):
        for dark in (False, True):
            report = self.report(dark)
            for width in (1440, 390):
                with self.subTest(dark=dark, width=width):
                    info, _pdf = self.render(report, width, f'{"dark" if dark else "light"}_{width}')
                    self.assertEqual(info['width'], width)
                    self.assertFalse(info['overflow'])
                    self.assertTrue(info['linksResolve'])
                    self.assertEqual(info['fields'], [['Intake', 'Reference', '% Target']] * 5)
                    self.assertAlmostEqual(info['energyWidth'], info['gridWidth'], delta=2)
                    self.assertTrue(info['cardContentFits'])
                    widths = [card['width'] for card in info['macros']]
                    self.assertLess(max(widths) - min(widths), 2)
                    self.assertTrue(info['foodFits'])
                    self.assertEqual(info['emptyMeals'], 2)
                    self.assertTrue(any(percent > 100 for percent in info['percentages']))
                    self.assertTrue(all(0 <= percent <= 100 for percent in info['bars']))
                    if width == 390:
                        self.assertLessEqual(info['width'], 570)
                        self.assertEqual(info['hint'], 'block')
                        self.assertTrue(info['tableScrolled'])
                        self.assertTrue(info['foodPinned'])

    def test_print_includes_closed_calculations_and_splits_long_meals(self):
        info, path = self.render(self.report(True, long_meal=True), 1440, 'long_meal_print', pdf=True)
        self.assertTrue(info['printCalculationVisible'])
        self.assertTrue(info['printDisclosureHidden'])
        self.assertGreaterEqual(info['printFormulaSize'], 11)
        self.assertEqual(info['printMealSplit'], 'auto')
        self.assertEqual(info['printHeadersRepeat'], 'table-header-group')
        self.assertEqual(info['printFoodPosition'], 'static')
        payload = path.read_bytes()
        self.assertTrue(payload.startswith(b'%PDF'))
        self.assertGreater(len(re.findall(rb'/Type\s*/Page\b', payload)), 1)


if __name__ == '__main__':
    unittest.main()
