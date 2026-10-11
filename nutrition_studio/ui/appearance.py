"""Shared themes, typography, icons and Tk compatibility policies."""
import sys
import ttkbootstrap as tb
import tkinter as tk
import ttkbootstrap as ttk
from nutrition_studio.settings import DEVELOPER_CREDIT

def install_combobox_theme_switch_compatibility():
    """Avoid a legacy ttkbootstrap theme-switch crash on newer macOS Tk.

    ttkbootstrap 1.x tries to recolor a native Combobox's dropdown by calling
    ``<popdown>.f.l``.  That private Tcl/Tk path is not guaranteed to exist
    (notably with newer Tk releases), which raises ``invalid command name``
    while switching themes.  Its dropdown styling is optional: skip only
    this legacy recoloring step when that internal widget does not exist.

    ttkbootstrap 2.x need not expose StyleBuilderTTK; on those versions the
    compatibility helper simply does nothing.  The regular ttk theme and
    combobox itself will continue to change appearance normally.
    """
    try:
        from ttkbootstrap.style import StyleBuilderTTK
    except (ImportError, AttributeError):
        return

    original = getattr(StyleBuilderTTK, "update_combobox_popdown_style", None)
    if original is None or getattr(original, "_nutrition_tk_popdown_guard", False):
        return

    def guarded_popdown_restyle(builder, widget):
        try:
            if not widget.winfo_exists():
                return
            popdown = widget.tk.call("ttk::combobox::PopdownWindow", str(widget))
            listbox = f"{popdown}.f.l"
            if not widget.tk.call("winfo", "exists", listbox):
                # Newer Tk versions can use a different dropdown hierarchy.
                return
        except tk.TclError as exc:
            if ("invalid command name" in str(exc)
                    or "bad window path name" in str(exc)):
                return
            raise

        try:
            return original(builder, widget)
        except tk.TclError as exc:
            error = str(exc)
            if ("invalid command name" in error
                    and (".popdown" in error or ".f.l" in error or ".f.sb" in error)):
                # The native dropdown may have disappeared during the switch.
                return
            raise

    guarded_popdown_restyle._nutrition_tk_popdown_guard = True
    StyleBuilderTTK.update_combobox_popdown_style = guarded_popdown_restyle

def install_combobox_element_recreation_compatibility():
    """Prevent duplicate native combobox elements on repeated theme switches.

    ttkbootstrap 1.x may call ``StyleBuilderTTK.create_combobox_style``
    more than once for a theme. In some Tk builds the style's native
    ``Combobox.downarrow`` (or its padding / text area) already exists, and
    recreating it raises ``TclError: Duplicate element Combobox.downarrow``.
    An existing element is usable: permit the builder to finish configuring
    the rest of the style. Do not mask unrelated Tcl errors or other elements.
    """
    try:
        from ttkbootstrap.style import Style
    except (ImportError, AttributeError):
        return

    original = getattr(Style, "element_create", None)
    if original is None or getattr(original, "_nutrition_duplicate_combobox_guard", False):
        return

    safe_existing_elements = frozenset({
        "Combobox.downarrow", "Combobox.padding", "Combobox.textarea",
    })

    def create_combobox_element_once(style, elementname, etype, *args, **kwargs):
        try:
            return original(style, elementname, etype, *args, **kwargs)
        except tk.TclError as exc:
            # Tk style elements cannot be redefined inside the same theme.
            # Ignore ONLY duplicate native Combobox elements that are already
            # present; errors for other elements or reasons still propagate.
            if (elementname in safe_existing_elements
                    and str(exc).strip() == f"Duplicate element {elementname}"):
                return None
            raise

    create_combobox_element_once._nutrition_duplicate_combobox_guard = True
    Style.element_create = create_combobox_element_once

UI_FONT = "Helvetica Neue" if sys.platform == "darwin" else "Segoe UI"

def developer_credit_label(parent, font=None):
    """Consistent attribution for application window footers."""
    return ttk.Label(parent, text=DEVELOPER_CREDIT,
                     style="Nutrition.Muted.TLabel", font=font or (UI_FONT, 9))

UI_PAGE_PAD = 20

UI_CARD_PAD = 18

UI_SPACE_XS = 4

UI_SPACE_SM = 8

UI_SPACE_MD = 12

UI_SPACE_LG = 16

UI_SECTION_GAP = UI_SPACE_MD

UI_NUTRIENT_ROW_PAD = 2

UI_MEAL_ROW_PAD = 4

UI_BUTTON_PADDING = (8, 4)

UI_THEME_LIGHT = "flatly"

UI_THEME_DARK = "darkly"

UI_ZOOM_LEVELS = (80, 90, 100, 110, 120, 130)

NAVIGATION_ICON_PNG = {   'light': {   'previous': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAAcElEQVR42mNgGAVDEqjah/wnVi0TuYYTawkTJS4nxhImSoLl9sE1jFSxgFzDibKAEsMJWkCp4XgtoIbheC1AN4wcw0nyASmZiywfkGsJ3kimhiUEkymllhCV0SixhOiiglxLSCrsqJV0qVofjAKCAAAffz77EHsl9wAAAABJRU5ErkJggg==',
                 'next': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAAdElEQVR42u2V0Q2AIBBDsbs4h0s4pkswh8PAvzGxrxITE/pPH1x6pZSpX2nd9kbPiJpTiJKbE4gFOOuxpOOyR5RCROaZQERTQSFK4kogSnfiCrmDvgK40dWojR72AmKOAdQ86iJiHneRax53kWv+yX8w9agOtjI++6/BXOwAAAAASUVORK5CYII=',
                 'today': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAAd0lEQVR42mNgGAWUAlX7kP+q9iH/yZVnorUDGXG5ilwDbx9cw4jXB5QYTlA/tvAkNQ7Q+TSPAxZSw5RU+YHxAaURPfA+IBSupCRTFnI1E+sIJnJdRmw80TwOBo8F6GFObByQFMnkpC5GWmQyZIcwUTMPUEP/4AMAo1o9UQnyaQkAAAAASUVORK5CYII='},
    'dark': {   'previous': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAAcElEQVR42mNgGAVDEjx89ek/sWqZyDWcWEuYKHE5MZYwURIs8mJ8jFSxgFzDibKAEsMJWkCp4XgtoIbheC1AN4wcw0nyASmZiywfkGsJ3kimhiUEkymllhCV0SixhOiiglxLSCrsqJV0qVofjAKCAAA+bUcPLTA1+AAAAABJRU5ErkJggg==',
                'next': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAAc0lEQVR42u2VMQ6AIBRDsQdwdPX+x3Jl9AKwGxP7KjExoTt98NNfSpn6lY56NnpG1JxClNycQCzAvq1LOi57RClEZJ4JRDQVFKIkrgSidCeukDvoK4AbXY3a6GEvIOYYQM2jLiLmcRe55nEXueaf/AdTj+oVz0cPy4qnnQAAAABJRU5ErkJggg==',
                'today': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAAeElEQVR42mNgGAWUgoevPv1/+OrTf3LlmWjtQEZcriLXQHkxPka8PqDEcIL6sYUnqXGAzqd5HLCQGqakyg+MDyiN6IH3AaFwJSWZspCrmVhHMJHrMmLjieZxMHgsQA9zYuOApEgmJ3Ux0iKTITuEiZp5gBr6Bx8AAH4cUYMJOZxUAAAAAElFTkSuQmCC'}}

ACTION_ICON_PNG = {
    'light': {
        'add': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAB+ElEQVR4nLWWv2/TQBSAv3c+20ERUkdUdagqUUbmTGFgqFhRUlXlX+jQAaYi12lZyMBfgUQJKzuZMtOxQ8XQhZlGqmP7HoMTJWlKY5f2kyyd/N69X/f8zlANGT8PQBSZG9f3RBH13lbI3lY4924JyyOJMCgEnZ2n/urKqb+6chp0Ws/Qsey/HdA0CKqSd6UWbEot2MSYIwSF5n04KBBj+mSZI8tc2T0AtrSm6jlI5cMtvUHFhcu1FpnvhCgy8OO6Uwtkvn3yWmr2C4Am6bc0/b0zkc2rv3DEsZvdPKUQXK9xBiCd9p9pVJIQ97NF4wD9GzKIMMS4MNpe17r3kdQNUL1QcUIuRozkqtqQwO4DkOYD4JM69fDUiRpFZA3fNGSYv0vik18Tm4KOnRy26r5vfko93GCUL55OrpDlxdoI+N683AGBhw6T8zR1zznsDaHCId8Vi6BFOr1Lc9R6qaP8mDSzjMunqAiiwBpGGgCauwtxOpiRFaqQGXUHxL1LmJSoJEGn/YpH/ncAkuzz6ODkTbkMZrmlTVXk8SQaRUOipqVEmy6nMIT/odUOursadHc1ON7+Oiu7jfKzSE1SPqop5WeRyAZopUEHVWaRc02sNVhbqbVLKPcdioh6b/VqdKZXozOce198oP3KGf2LO1+Z5XngS39C5d+Wv9JuwiAqMIhzAAAAAElFTkSuQmCC',
        'edit': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAACbElEQVR4nNXVv08TYRgH8O/z3nvX0gpISk10dO3o4mACBjddTxNDp8arkhjDpIs5u4qLcRFCUy04SP8IaRycHGXt4GJKAYnljvv1Pg5NAetRSsHBZ3xz7+f7/njuDvhvyrYlzDXtX9DUEyTO0eYDPPvog5m1yjd6x8+QxgS8IACYLFarlEivQY58nrTe3wMI3eOSQ+oEa0liJ6cmJ6pVSqbzUXvbEanRFAL/IYCPaH6j4Xdg2jqWikFmvL0g0mN5dn/tk5QJRCFA9BYAcCnHnZWctqzFDv5gOU9GqoIgCEFkkNRJ7Tv5rXJhFaapoVaLTh/Qxa3yrNBTKxz4IQkhWWgue661VS6s4tqijq/FoDtl8Dvo4oUu7vkkEwarqKFc9852pbCBKVuifogPHnAUT3Zxw2COGlrozLQqVgNTnyTqN8PeqScHHItzIwicmday1eis/G8cOKmL+uJ7M7sHeCkW7x9wDjhw3BGZtoGlon/YLcPhQGyb2gIoqYz1blboiRUOfZ80fSi8N4AAm2DmKDPhLghNzrMKAwipAxgKB47ewZStASWVuei80tLj8yr0XZKGDnBzWByIuwPCKIQOLTU+ojzne+R593crVgOPXyfw43II25ZYj5GmAWzkGLW7UXzANBTqAEF7rtrbP1mItqH2XrYqRQcA8OaJ13ep9QF3wKxukaYHItj/EgrjdsYqJ4i0KG5y53kiImaAroL5SmsnNY+aGQDEfwasQwBQRHydjOQcq/AZANAJ7yJ120TTgdBrZNF8ugkEnR8ScezXNDu3dgFo9oWPlhgZY+UmaTNrOiiRQqc7eWDgLPUbdoddO9ZcN3sAAAAASUVORK5CYII=',
        'delete': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAADEUlEQVR4nMWUz2tcVRTHP+fcNy8zadJF4lRaVAjUhQNFVAIh0o6DgoILFZluFMF/wJ0rF9NZuPAvcOFGil04Ay5c2EKFzMM0FKoIgkF0oa3ShI5EbR3nZd5997gYB9rkxaTUH9/tPZzP/Z5f8C9L9ntfqdfd3wU0kiQH7J/70l2q0IGB0GpJr9eLdRjeBkoEElNTAAkSUOpAFir6Vi9JRmfApMBJIWClXo8aSeKTxeVXFiqzH2xlGZHcGerNmCuV+H5469X6lbVz1mop7fYuSFQAtEaS+JV6vTzc3j5/PR32AhwbBUMYOzAkxCqkub8+dOE8wPu9Xvw6pJMchQ6s1dKvu+vR1qGNsw73eGb5JRMOR8KhPIhNgg1wauKNgRi3gIUp1SOZhRdOXln97gxIG8IdDgyEdtv6tXqsxpNHyvEDBg8HMzKzXbU0wIkQq5KFQBYCP/vRgwLfdppNpdvd7aAF2oaw+tjyselyeflmtj0I6OGSUPZmqiIGmFlwIppbCCbo5kwUzfya+82nP/9szUBkrxLtVG/p1IlZ3HvD4I+Py2FThsRgvwkyW3H6+8Dn7zS+WH13UoWdTS4EdGq1uFqtBh2E7nwcv9jPtj8W5BkxuwpyNVJ5zpt9EokserP7dMrmN44evdnsdsNOgBYBqtVqaCSJB+hno4xp97JABnIxdvLG/aWyF7E3RxY+ciLinctOd7t5Ua5CwG2ykkip3++rGV8G7BGT0U9b+SgyZEGxmH3OxH4AAE6vr4+AVCAsX7489GZgeBBjnz4eCABgfy0Z40YeWAcGCBImrLs5nQcCdGq1GCgb6NrSUiUSASEa37d7BPgQ8l8qFQOeUOSbodeH5lwpVws/BDSze2myYXGsqse1/BJiZ4EfnUSPbo7Sc7lENQc1MKkMK3vm2XlNb5eYyYUZFz0/p/GHaQiURIhUGeSeaXWvqQgbaXrh2h/X0k6z6aRgF/as4WTtLy2ePDXlZH7gx1OkEoKJODHNRSwM0vKnz351cVB0Jv4T7TsFnWbTVW/c2DPuqSTJ/5efT/QnmThkVuJq/7IAAAAASUVORK5CYII=',
        'drag': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAACTElEQVR4nMWVP2gTURzHv7/37q6xqdEgFESHglWh4OQq3CQIKXZ6HaygoRLrIII11eJwuUURrCAO/lmKoCDeVBAUXJrdTRQUFQengsTGJk2Tu/dzaKrX9K7tSbWf8TP8fu977/d+B2w3Silp246xWZ8Ix3FEEp8QJgAYzF89drJwXf3RMR6gqCqRUiklPc/Tg6PFYcO0nplWCo16dTq1r3vMc93W0GhxmEJ+r5g/X6lUtOd5QWetyKhzcwMEgEE0JqTE4kJ1SUgj3/hWyQJgDboQ9pUgvbNdfM2BIxv09r5nAATmBzoIsKMn06UDfzq1P1sBQAJ8P+yzsvZTKSUBcFS9GLbmDtalfSoAqycnzm8LcbEIYNh2SWb6F28YltmntT8x8/DWVziOsGch1ng4AnB1Z6HIeLbtSIA401+/mUr3FIU0lQ745YmRixm4ru70x0+Pp4ESRx143e/HRIdYazQbdTDjgJE2rXa+w2HfLX0ToMgJimxQLkMDTOzzlWZz6a00zB9MnH/x6M53MJP2MR72M4/vzv/FmC7HVcqxcqeuZTfhkxMex6OFgrmRT8qWJIi5ZEcAjNzZ4sGlbPONmZFfcueKI1heH5E+nGrDBrYNARCTQbctq+tI4Ld2E9P0YOHyHhCxMDAV9kNnLu1KtOxWIOaPJASsVDeI8NmvtZoAAMaHsK8HRmtld3US+csrl90AYKp+Kk2if4ENy+wTkiZePb1XheOI6ixW+ddPpmpAjwCw5iX/czZasaTUczE38I7KgIb7e9fE+f/PL3MWK3vdmvlOAAAAAElFTkSuQmCC',
        'drop': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAADAUlEQVR4nLWVP2wbZRjGf+93d744CVSx0wCpGCpVrUgWBoqQGCwUhBgqMcBlAlLaxBVCLRMrJzN2aocKEZyaNp3stSNS1akMrM0AgogBlIo0VtvYjn1338sQ16klO7kUeMbvnvd93j/P9x0cBmFoCKrOoWIOAfm/EgMqALnz3782VVyde/bsIJiDKaEBIXdhdcZ42Z8YHf/xaPHmFyBQCN1/LxDMCqCi8SsYk9UoskryHqApGkghUAssQIb8PY3adXEco0gzTfJ0Al00t5/4iHT5mjouNRGvk2okzy/wnBguEFQdwjsuB/m/xxts2+E2q80nB5Z3alpYno/3owwQUAHRXLFyyXWzJ3faT75+vLK0Za1x+pwZVB2W56Pc0vUvTWb0hNtsfLNRObe5+1F6xH6BoOpQkyS3tPKukz1yFTFkkvbLwEc5s5VsM2G64S61+WRyceW8+ONXjD9GFO34IEUKoctdel3176B2XwHB8Jd2GnXbeoR42Q/zxR8qf/ijDdAY46AiDycXb5wRf6ysUatj2w0EXRs0ogGL6Y7os29njP/CbXGc4yDYTus28Kbx/CmN23+qMmncjI8ISRIvbH336U2CwKFW69vdABeJElSdrcrna07cnFNr10AxrndGjJnSuA1ijhkv46tI08adT4YlHyLAroOCqvOgXFwf2dx4Q+POLTwf1HaAjrgZVO3vttU6/XD57C0KoTso+ZAR7Y2JUA0lsQCTF26smpEXP0YtNmqtO1Fz7kG5uE7hjsvdd+Jn8vXd+OGXqBC6TM0qE/XdLusTNp/buSzGOy5J+6u/l8/+xkJlhOZYxMx9oVSK+4rbr5sTF6/6Q4X3w/sXn8b1cu11EIaGtVk3P9FYxXivi41+VsSAdqsRAXb/x6oWwe6dqyIyLcZ9iSj5YLO88CuEAiXr9toqoUeDaxnVsbfNeO6YqD2JpH0LFVULcUSSPHoV+IVg1lDr20FooGTz58rTZvTIWzZuxNiU776oOv64ibYfb9SvL97bbw//BfqM8w/iGzEhTPS8sQAAAABJRU5ErkJggg==',
    },
    'dark': {
        'add': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAACI0lEQVR4nLWWPW8TQRCG39k739py4sZtJDuRCAUFtStfGdEgJEIIRMpvoIAKdLGgggLlPwASiRVEQVqfK9eJROPCdkTKIEXGlnP27Q7FcY4tAt5z4GnutDOzM7Mz+wEkgZnATIlsTPE8T1z1/68gAFhr7sq15q6cHJvF7Eg8T4AZm9+qN/LZwnE+Wzh+3Nq7CeZIdl0HZdcVIGIovJG5hVWZW1hlS7wEEZdd9/oOYoioHl4MdXgx1KY2AGCbq1KLyDygGGMDDcjZWr8zlYHnecLfcQV8H4D7a7Rjl2s1CJyPu4YBKtdqdiyL8AHXhbvj60qlMl5G402z2a7ecXLZLwAw6vXffyjc3zKxixywJ0AVvdH+VHSyqddqMGgA1qkGiDQLEqSYdclOyycAoIKgAYi3rNliQVoADKglK5MpDfujZx+X73XiOcdbf/3rfja1aB3JfG5FDQIQTZdHKwU1GAIARMqCJZ0pObOGlZEIvndbox/q9v6t9T6QoMjzMrVEW53Py8iIVzoY2nFmDBBFnyVhWyUAUKPwlAiNSxkAIhbSCTHQz98V77Yvl8iQeYts1KZAMSRxvgiOgmVAxm0KFMNIz7+yTWcSTQQ8PDl4sH12yNtnh/zopLo3KfsbxkUWQGAc1QQJziJeYUaigw5IkAEzl+20I+y0k6i1ZyrXfV+DmWDhadDtNYNur0lKvwAz1X0/cUZ/Yu4r05j/felHzPFs+Qn4afRF5GIprQAAAABJRU5ErkJggg==',
        'edit': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAACPUlEQVR4nNWVvU9TURjGf+/l3rYkfJigJrppogNdHBgYHCTubmhi6CrGAcOki7mwymB0UShiqFv9IyBxcVBjKG0EA5i48BHRgBbobe/jUBuxfBeI8Ywn9/0973me954D/8vyx+Sm06o7BrTsLyHJOTq0/sBTn9Q5OKnL1fs1q0myvj4MIJlTqr6ZdCzG62RGN8ygYldtApINvcON92HJnFKNJ0gsz5P3ohCK22DKniqL1yTgZ/G62yxYzjDQfJLEylfWXY9osQCO8QwgvoRqan7wrTyAwQ9KjM6oOJzV+vOcwtSslJxQF0BnrdNUgScn1JWalYazCkY+SqMzylfglW8OD89pY3RGGpnS7NP3aoXyv1BdZ9UbO8G72yxITqgr2sDLwjoFL0okLDEX5Ll665LNjY3J7eiwYnXtniHvBl9dLsP9HeD76hy22vJiWrNP3ugcbG/Lv4f7k4ocH9wvX1bJ7NHAN02RzPexeB+2MsmAG6O3WCBwI3hSOdCe9nKg/bUEWukqOaFHrxaloYzyqfKcLxzGlq0FDo1uBJpaqF9b5Uuwxs2edpt7PK3omQsUdxOJX0HXzUrbC4wTAoQOD77N873O48fnKR72X7M8wN2LtnHQ7mFTBr7k9JuFwxkl3BithZ+My6PJKRGVQ2kXgAlUZ5wPxdlm6O2ME5iZqk/gAKGM9voG7pQC7mPlB3HP+yQENwqFdeYW4R4QSDIz07a16QU1LC7t34amFhRzsOxp8v1m4e+2ansPDrp+AfukhRJ4ytTJAAAAAElFTkSuQmCC',
        'delete': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAC40lEQVR4nMWUPYicVRSGn3PvnW9ms9kdzQaL8YcETGEWCSg2CtpYCBYqYVOm1EIiaEyV4puvsEiRWIQgakAIpDCChYUJaLEWWmoVEG02KEuQDclkd3Zndu53X4ud1f2Zn1X8ect7D+c57z3nHviXZaMuBUae+5EZiqI00D9a1V/RQAeSjGbTOHQooxXfAyqQvgFcPySBewHoUQ9nWVhYp9mUme1yEgZim01vRRF14aPjNBrvsLIMzp3aFpMS7J+CxcXvrSiuCpwkdkK2AQRmICuKqPyTGorXWfptHmgQe2xzECrQWVtEdr1/lplZZzPHwCdSnjtmZwOL967g/VOU8VsS03g3SUr6M1zgnFGmNmbLGIcJ4SEUX+HU6z+T52ZFkbY5kGSAuHQpQ5XneODAI6AjpAQxbtS1U85BqGzcxx6stB41+Emzs5tOdzuwoki6eLlBtfos7dU2paap+hpl6ZATkjA85koUhXO3qU7uZ6V129598ztJtrUPo//BxQ+fJOz7mF73ccrUBlXBMkwtsCmy6grdzjl7+40PtvZwa47BY5rnGZB48OHPmK6/yv3WF4gXMd1CdgvvX6KMXxIqz1DGg2STMxys3GduLu2cIjcIACQrighAq9Xj2JHjGD2wr6iFtzgwE3HhDL31z/HeSHd7duJEOSjRMEDfikTwFebnHegHpCdYvfsry61AqcOYyxizJkYD+rKiWEd0MJKdPr1GKsFSRIgxfdwTYGvsxmcYmfNvAxLAxpTsfXnuCaA8zzBqCKfz5ydwHuQCNt7KeECMJY2GEE9j/IibeIypekmWFkA9xtgZvE3/kGWE4GjH13C6guwXXDjGnaWrSEfBHSXJoD600KEAgWG6wcS+l6lXPqXbhRDAe+isQbV2EnNwZ+kG96odzc15M9v1F4a+4eZO0fuXn6dWnaG72q/SEoZHviRYYi18bWdOtnfuoP9MY6dA1655bt4cHlc0S+N/qHxTvwOKFC+TITh4hAAAAABJRU5ErkJggg==',
        'drag': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAACLUlEQVR4nMWVT2sTURTFz30zmSYprcZSJRak4J8QRAi4dZF+COPCVXe6Vgpdzc6NutaV3c+XyIAbFyOd2kiTUKXTUAMNNrWlNJ0mc9w0ZawTnBFtz/IH713OvefdB1y0LMvSqtWqHpcnEkmVhCe9XADArXsP6t72w7g8lizL0gCIW/ceNbwO27s+Vxreu1qtZpCU1TPccZzUyZnfFGl1enpaABCCJ4ZhoP1t6yhljM3vB0FORDgQPA3zdPrqRKVSGUS5iCzQ6XQIQEC89X0f+eszY8f+0dKEUl2SohFvwrzX2963LEsTEcZu03+dwVDhvoaTM4pfiEbZEpKwbVubmrn1IpPOzvYP/IViMb9hmqYql8vqLCepRCSIVXX4Qpfr3st294itzgHdxubah2ZzEgBWmq1fuOu2x0lK7BSd2hC50+/30e3uQICbehAYAACyEOZkLzUqQZEFbNsOSEpKk+d7+3ur6UxmNwgwf79Q+E5SdE2ehXmpNPsjcUxxMh+rVjPef/JyQzhsw1n+VyJ5GkfHcVJ/4kn1TxxEzsA0TUUSn9dbt+9mp5xrufGvy2ubj4eXR/FEy65cLisR4fGAryYnJu/1Dg8vK4Wlj43GlIiwP+DrMHfdjUuJll2oHU1d15HLXQGBL32lfACASCPMRdLHo3ZR5Jc3Nzc3ICm2bS9qSjGTzs6OBamFUvHGnmmaamdrfVGAU14s5Q8SveTzlJDUqtWqbpqmisHPXz8BhpGgEqk4etYAAAAASUVORK5CYII=',
        'drop': 'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAC7UlEQVR4nLWUT2wUZRjGf+/MdLbbEbHEVCnx0MRgoEpAqzHxgsF4IvGg3ZshkYASAp68ui5HT/ZADE2bJsABhitHk/WGB9EmsqupsZ4kRLQr0O5uZ3fm4bA7bZHdMvx7Tl++vN/zvH+e74WHQFFyQsl9mDfZIdnTIQbUJT99VbvmftOBjXcPgvOggKLkmMHsNe3OB/wQPMd309d03AyKZXmPLTB+CQOTjO2uR761SoJ4H0xPpILJSRKAkQZXVhvUXA/HHOpZyDMJpLjjkzPrxiv7u8yBUUymljyywKOir0AouV2XbGrHNK6fbfvarGAWA5Q2IR/dghXM2pvF3ScgycxMZ+Z1cuhZdjbrfHnkVVtyIlwGNmQeyi1MWOvML/p8KODl6D9OfbKPfwDM1i18j0AouWYWz1b0XjDMlOtB1ORF4KMlnzjoukfgFQoWT8/rcLCVb4a2wN8r5MzsaLet7ZTznhlUQCBDXG8sU7t1EwYDPpytaG4oZsWMtuOCGf9OV3Uwv5WZxjLRym0wqPZq0X2DSVv07U/anQu47HmMmUF9mcuO8ZafZyRq8pcSnvfz5DCIYw4dfsXOToZyLxU6s+tZQdq/MJR77HWrthsciBOqAvxBDprLyGoDzNjh58mZUW/V+bgfeU8BgELB4jCUe3Sv/bn0MxNRk/O5PCQxESLyO+fF+m3ePLLHzhfL8nqR90XqaUlrCcxUde7iDenCdWluQYvT8xoDKG/cqD3+Qt9PVCzLG9+Palc7VQ4vktx5ja8HfMYaNb74dML+mCtrMNhPq/I9Vnq38x/SGfbKe01sakG5zOVuwImp9N0619qhKDnjFbyaOOf77G1F/GiGgzpLToYhXMeBRCSmzhqncy9zGPUGeMHafHBoF78Xv8JKJUu8tCxAp8H3jXe2bWdHHLPTybgKJVAMUQTLS7yE2cJ42JnfegVFOaWSJTO/anTwGd5u3qJNkm3bJkL5YZyVm9z47A27sskcngD+56S7O1tQ8Uv8lw8AAAAASUVORK5CYII=',
    },
}

# One-to-three branching icon for the saved-row Distribute evenly action.
ACTION_ICON_PNG["light"]["distribute"] = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAADYUlEQVR4nLWUz28bVRDHv/P2h13X6cbrNb+EUFHaAyni0B8H4MAfABdUJRIlrjmAaDi05Y7k5JYKqRccp61UImjTQ3JESIgLQvw8IFWNRJBKKrUXVLWpY6eN49237w3a3dhNU4hdI+awu3qft/OdmTfzgJ6MKX69UTYLI5Xs5mKy1sVE1x3lsgCIvVL1UP7F537jbGrJffezUqSasJ2tSxRMYOD50bPpZjq9KFKZfQgDgJm14Jdrs+NLscjkpO4/AyJu2qZFDI9DHxxKCdMmDsmJ+dKBHYPsIkCMkXmjNndqjcEfg0SLzJSlW+szq5c+/DWOfmFU4T9bOam1O1b5MX98Ohwuz9uPHH7/GWwTIVJgxu2an0aPti0CJpQn6F8C0e4N73siejUU0mvsra/F9R/+nR/ZOTHB0bmhH3OLle/yxUoI7l6abRlEPxAXSpVnmMUFDRoEa35Y4+jF0fMVgPYA/AsDqr2+6YKFaWli9cndL078HFdiclInDuJenmB3bPorI+O8qTcaCkwE4uTv6DvRSc6MkfT9Vk7MZGcMHWzcVoqGG1fG6+3aIhkUikIc1BsNaZnq2ayR2c3acWGlc2IPO7v8VpbBPwGsTNDjvOUP6KD5AzGeymQNP/bXFnCOVXPO+FxusyRCi4Koo56uzRXX7n3+/n3dWie/cNBo15VTg/SPnCFA0L4mN/vOea8jQCJ8wWw++JPIOBylr/T6TUPZR5OrgonkwD7dvH6TSBzZkYuIM5MS121DvhVlIaJJrV8+eQ2hPENW2iZ7l8Wh/KY2dGcWIwsCowti5dJHVxEGUz1z5X9bG7r7ZeQ7yXk++ciPTX+dL51bcUqzg0nTMPXFj1VzbW7GGxYSHcsK3/OlfLpx+UQde+NrWvfFr5xexf6EdwYmNzLlmIWscgwl7zQzu9cuflDbOjD98uQSOz7ztjHg3dD36dZq3fzLZrHsFiufdia4VD0qsoXl3rmx7BarUxGLS8RaHSJzIM9BCxAECAPE9HrbgVB8GCnbY7nROwe/1hEgAQkdRve6BLOAVoLBQafvBSQ9MUfwUECLFTJsg0w77gay0qCg1akxaY45TNk7lwmPBe4NvXTeu/XHIjMZpDXrMCCZai22HaxkrBnvQeMqm71yn0KFa1ub4H+zvwG73hg7V1kZTQAAAABJRU5ErkJggg=="
ACTION_ICON_PNG["dark"]["distribute"] = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAADU0lEQVR4nLWVy2sTQRjAv28mO9m0aZPU+jrYkwhqKfUJvv8AvYjYm+hBjyreFIS0J+sDTUEUvQiCl/YogujBgy+EttFYetAK9iKKrcY2MdmZnflkNtkYVNqk4AdhJ/ubme/9LUAjQoT2sS/9JHJ9guL17xYTttiGNBEDRBrKyS19fXtHOTeTmVHvqH0XsEVkQSuoauXVl+BGXJVrSThrZQkAjCbf592nN+NkOk1sYADNkj1ARJpjsw4CdHpFAiWVEjGOJqISlm/cuLCRi8rhYeL2eW3UO3ZjUpduThrKjHk3rHeNhKghSVcvyox5z4ZeS3+YSNSHcCFhzShBxjQZAu89uI2ei9T/sRb1/zvxzKbWkGEWzhTzzCocAbBhovqN/QBk8wZLkcy49yQz7vmNhCaUYKM9YLVeelVY5Qr3NiEkbSlSlSMwIDCAgD0A1E4ELwFBWxiaigbIiQnjS3X+ZK/zor8f0JZvcIF117o2NC7vJzrF/h+zUiMBElbO23VVVTVnZCyp53YdaxO8XFCffxZ+bji7O5EPYwsDiKYat+SPb1IhiNXtHaJ1WVx0xGMixaMi4U99iRPQcwLSDpN/8empL22lefkUiFZ0xIpemIdAwYVcPnVvmlJUsYktTwDL58E9sg7njq/H+SKfwTWH1/AwHk5bHP/kOyqcAYJBJ9lxZZQ6awpa/VhXfs5/zxnfaqM5J81HJHnI5sb+3Pn2tV8n9EfG2DbL9QKcDJKJuu8ElwesF2yYiJ/aHH0jS/qiG4+IWNxxvJJ++H2TuNM3ArYU2ent0azvmcGGeJvjyJJ+NNsr7tq7A5fDxVBWPrieUzPXspS04zgsx2b5haf5VMgrjTZSrTUqH/PL0ZVntmM+6FysTskm+bk9ye8hrzXM4GNKxFeD1gJUi4TWE934rb5hlsorQyyrDqa6zAcj1TQU1CcSMJUZ8y7XOnisfCjVZaaa4uNq0LJKiLTZEm2JLCsXNABDYNx+B2BXrd0Jt4oY62yYR4IRsPO3AobKV6ABSJEhpn1gZEDWDZSmOQDJmgJENiOiwJUruK0LtxWgXIBajBEp4H4zvFjhgYKeXn7rbQ5yaIAbUiQdB32vlAsvmDATN7tne7JonIa5w5039UXw3+QXq9NcdXr3nlAAAAAASUVORK5CYII="

# Three-to-one companion icon for the context-aware food transfer action.
ACTION_ICON_PNG["light"]["consolidate"] = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAADLElEQVR4nLWVz2sTURDHZ97bX221ptkUa9WL6EHFXqw/DqJ/gmJpEcxaFDwUBBHEa8hBUAR/0MRWwYNKVerFiycPgtSDN4u0Wg+iF0ViY9PUdje774283SRN/NXU6sBuIJ95M/NmvsMilG3NwSsxSqxiuOATNek4e+tkvsIinopRYsOyOVMvO5k9pMdb32il0iRnNKlLNhV3rl+oHI472cOavfF1o9wgPmU72fOKaaEHo25mWGspcAEYAnIO4MsDlQAMYRfoVgf4XkMcGAcg2F9NQAA+CV8AUQBEDGTACMCrBFAcl8sx4mEClOwLcJ0j1zgQAeoWYMmdrlZIkAOmc1gO9yMeJphu5jcTC8VXBDJGQnD0SgXfNF9WAuSatOGEOzfeMBdewXfdKld3xHBYycwD28m+qwG4Uh45pFIMJrdjm5V7zhnb48kgUXTXzoRs2wTBp04eqm3BH0PGdy/FfZ/ihXsDM4sqUvawT2Ay45II/OLdU3lApBqZy7AeJ/MNpAiKd37L50AIn6MQAIoTLiZQwwYw0WjRbef6M3IyFP6jNFL+RYAuAOT2sewYORlRz5UD7lS5hNR5TcxKL5HanMw+xvh9IOoAkvhTKzFaTKCoYkBavAWpco0FEv656SbtFqz7KCCdrglStvjRa63hWbOlephZLpk5T8xb5hME2KsR67R402wx0Aw0vapfIDgv3D4ezaZsdS1Sw86nT8/+mNQ+cXG1176bQ3EiKtaM4Uzw2SqMnKkLVtuNanF1LJ2WkUP56R1Vi4Por94s59++R2S7VHuE/PaeC6Mn9Ek91erO1ASvmcEfrHeUK4XZycGzaLZcUpsqfe9RftPnHiVtxWDFNjoa6TyZfWz3D+Xaem+siYorL9rKjVDNp70/0xE7crWrupz/xVLLC8waDWg7w92J/hsT9of1H+PJweONJluih4RqUTf0XbbmTXOcWS1b1EeFCCUJuSM/MjAZJgnV97c3QKR5Q9MRsJ0Cj0iKEuoGI4Zq0BAq6Q+2RAIkJdP8yOlZAjqDwAQazYZ054a+bvr0Iqz+n8i0LMe4c2VrvP/m3n8Q8BdWN9DG9f8dg+HOdXByc2QAAAAASUVORK5CYII="
ACTION_ICON_PNG["dark"]["consolidate"] = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAADPklEQVR4nLVUTW8bRRh+3pnd9bpJbatKlTQSh0rhEIVUorTgE/wFBErvPXDgQqgEZ5NDJeBA7LZ8tH8AZIQ4ceJQCRUFpNqhauO2gKASUjmEBNeJ092ZnXnRbOyNW9HGweKR9mueeZ/3c5bQQ+Xq36XC0ZLIW7AvQG88R5t9bhReuNvyqn712LHCHU/plkp0y/q4e6EZv983Xm5Er01Pl24PzQe4W1vV5x3nuRsxTuXHxaTasSBBkD5gGa/0BQTodO4QpuIuDc2D8XLmAGCtFYxlm8BCJEoKMOKBChycB8d7GVj85QeQnh9IZkY4BkTb2Nizp/UD813ayByE8K9sbeAmIykZbaTq5h6YMPipbx6y/9n2pr7BoOH4KPfARN2MB5jJParN6ItqU/22t8w0Kp8SFWYx9yXozxn1vfD8l+BtTUzOFtqOWwN4ugHp3h8KdU16/ovwaGJyFk/kJTpH3pwvtgeaDJw5Q6baiKNEK/32fGGTiHigiXY3wrhrEp0szgdP4rdNorVViXG8yyBzsNsr5MbGc/6FVfVdtRmneXO67IbGgkAnAJa1prpWbcZmkHeDS1K+wNZiR3tpRlkG7wG8lMZh3lWR+ZyEKLOx1KswwJZ2i+mUCERcdspMqX7qHAz2PfnQaLz1e+vX7UqFBRHZvkSG2g9cwBFgzOwaO0QGHLf+MHJm8lsA5UCo6XxxvONpBPHAPhlCnj1Oae37eKREzutimTp4DB/cXj98fOEZeb+pXALwD49Tu43w3POPimWTM9Cf9F/Ux9ISWbehf9WZ3cGhcKsws37L3BNCnHbH0ih7j1i97rjKVfYGbR5r/v6o1zltWO26eufKL8yXf2auNdXXbrQXetzIqHPPSSP+5tJNvX75Ohfd4coO2qhgVwpmcekWT324snXCrblv/B+oZMLDBS+GFbzYUKc+XjNrU3fs/WojPusGf5gsnhpGv8YfrSD0cvpGvug/q3ackbFJkswvngxbbrTd9P3nDIiIO2LDJ8JRtQM2WqsgL4X1RNHxc3NPD1LsJ75QZ7lUnujA8jnhWXOo5Afdjvq0/dX5H12J3E9yvyD3R69UyyvR7CctVR5d8F8w2NCDzP8/si8lI9/IbAYAAAAASUVORK5CYII="

def nutrition_palette(dark_mode):
    """Read theme colors without changing styles used by other windows."""
    style = tb.Style()
    if dark_mode:
        p = {
            "text": "#F0F4F8", "muted": "#C5CDD7", "heading": "#E0E8F1",
            "accent": "#91CEFA", "background": style.colors.bg,
            "tree_even": "#303840", "tree_odd": "#252D35",
            "tree_heading": "#344452", "tree_select": "#176995",
            "border": "#899AAA", "button_bg": "#303D4B",
            "button_active": "#42586B", "banner_bg": "#2B455E",
            "disabled_text": "#B0BAC5",
        }
    else:
        p = {
            "text": "#263545", "muted": "#526574", "heading": "#2C4358",
            "accent": "#135D95", "background": style.colors.bg,
            "tree_even": "#EEF2F7", "tree_odd": "#FFFFFF",
            "tree_heading": "#E2EBF3", "tree_select": "#21678E",
            "border": "#8295A7", "button_bg": "#F7FAFC",
            "button_active": "#E0EBF5", "banner_bg": "#29445D",
            "disabled_text": "#687C8E",
        }

    return p

def configure_nutrition_contrast(dark_mode):
    """Apply the app palette at startup and on theme changes."""
    style = tb.Style()
    p = nutrition_palette(dark_mode)

    style.configure("Nutrition.Text.TLabel", foreground=p["text"])
    style.configure("Nutrition.Muted.TLabel", foreground=p["muted"])
    style.configure("Nutrition.Heading.TLabel", foreground=p["heading"])
    style.configure("Nutrition.Value.TLabel", foreground=p["text"])
    style.configure("Nutrition.Metric.TLabel", foreground=p["accent"])
    semantic_colors = ({
        "success": "#67E4B3", "info": "#9CD2FF",
        "warning": "#FFCD77", "danger": "#FF9999"
    } if dark_mode else {
        "success": "#087448", "info": "#125F98",
        "warning": "#8C5900", "danger": "#AC2F2F"
    })
    for status_name, color in semantic_colors.items():
        style.configure(f"Nutrition.{status_name.title()}.TLabel", foreground=color)
    # LabelFrame captions are separate internal widgets in ttk.
    style.configure("Nutrition.Section.TLabelframe", bordercolor=p["border"])
    style.configure("Nutrition.Section.TLabelframe.Label", foreground=p["heading"],
                    font=(UI_FONT, 11, "bold"), background=p["background"])
    style.configure("Nutrition.Metric.TLabelframe", bordercolor=p["border"])
    style.configure("Nutrition.Metric.TLabelframe.Label", foreground=p["accent"],
                    font=(UI_FONT, 10, "bold"), background=p["background"])
    # Profile fields share a palette. ProfileChoiceDropdown uses non-editable
    # labels inside these theme-aware frames; unlike a normal Combobox it can
    # never display a text caret, and unlike a native readonly Combobox it
    # doesn't inherit an uncontrollable grey background on macOS.
    input_bg = "#2F3742" if dark_mode else "#FFFFFF"
    input_disabled_bg = "#343B44" if dark_mode else "#F2F5F8"
    input_border = "#788B9C" if dark_mode else "#B6C6D4"
    input_focus_border = "#91CEFA" if dark_mode else "#216B9B"
    input_disabled_fg = "#AAB6C2" if dark_mode else "#697C8B"
    for field_style in ("Nutrition.Profile.TEntry", "Nutrition.Profile.TCombobox"):
        style.configure(field_style,
                        foreground=p["text"], fieldbackground=input_bg,
                        background=input_bg, bordercolor=input_border,
                        lightcolor=input_bg, darkcolor=input_bg,
                        insertcolor=p["text"],
                        selectbackground=p["tree_select"], selectforeground="#FFFFFF",
                        arrowsize=12, arrowcolor=p["text"],
                        padding=(8, 6))
        style.map(field_style,
                  foreground=[("disabled", input_disabled_fg),
                              ("readonly", p["text"])],
                  fieldbackground=[("disabled", input_disabled_bg),
                                   ("readonly", input_bg),
                                   ("focus", input_bg),
                                   ("!disabled", input_bg)],
                  background=[("disabled", input_disabled_bg),
                              ("readonly", input_bg),
                              ("!disabled", input_bg)],
                  bordercolor=[("disabled", input_border),
                               ("focus", input_focus_border),
                               ("!disabled", input_border)],
                  arrowcolor=[("disabled", input_disabled_fg),
                              ("readonly", p["text"])])
    style.configure("Nutrition.SelectBorder.TFrame", background=input_border)
    style.configure("Nutrition.SelectFocus.TFrame", background=input_focus_border)
    style.configure("Nutrition.SelectField.TFrame", background=input_bg)
    style.configure("Nutrition.SelectDisabledField.TFrame", background=input_disabled_bg)
    style.configure("Nutrition.SelectValue.TLabel", background=input_bg,
                    foreground=p["text"], font=(UI_FONT, 11))
    style.configure("Nutrition.SelectDisabled.TLabel", background=input_disabled_bg,
                    foreground=input_disabled_fg, font=(UI_FONT, 11))
    style.configure("Nutrition.Invalid.TEntry", bordercolor=semantic_colors["warning"])
    style.map("Nutrition.Invalid.TEntry", bordercolor=[("focus", semantic_colors["warning"]),
                                                        ("!focus", semantic_colors["warning"])])
    style.configure("Nutrition.Invalid.TCombobox", bordercolor=semantic_colors["warning"])
    style.map("Nutrition.Invalid.TCombobox", bordercolor=[("focus", semantic_colors["warning"]),
                                                           ("!focus", semantic_colors["warning"])])
    # An explicit text+background pair is important for Mac dark appearance.
    style.configure("Nutrition.Action.TButton", foreground=p["text"],
                    background=p["button_bg"], bordercolor=p["border"],
                    lightcolor=p["button_bg"], darkcolor=p["button_bg"],
                    padding=UI_BUTTON_PADDING)
    style.map("Nutrition.Action.TButton",
              foreground=[("disabled", p["disabled_text"]), ("active", p["text"])],
              background=[("active", p["button_active"])])
    style.configure("Nutrition.Compact.TButton", foreground=p["text"],
                    background=p["button_bg"], bordercolor=p["border"],
                    padding=UI_BUTTON_PADDING, font=(UI_FONT, 11))
    style.map("Nutrition.Compact.TButton", foreground=[("disabled", p["disabled_text"])],
              background=[("active", p["button_active"])])
    style.configure("Nutrition.Banner.TButton", foreground="#FFFFFF",
                    background=p["banner_bg"], bordercolor="#D6E5F1",
                    lightcolor=p["banner_bg"], darkcolor=p["banner_bg"],
                    padding=UI_BUTTON_PADDING)
    style.map("Nutrition.Banner.TButton", foreground=[("active", "#FFFFFF")],
              background=[("active", "#436785" if dark_mode else "#3B5A73")])
    # Keep the historical Edit button's warning colors with shared sizing.
    for name in ("Nutrition.Edit.warning.Outline.TButton", "Nutrition.Editing.warning.TButton"):
        style.configure(name, padding=UI_BUTTON_PADDING, font=(UI_FONT, 11))

    style.configure("Nutrition.DB.Treeview", foreground=p["text"],
                    background=p["tree_odd"], fieldbackground=p["tree_odd"],
                    rowheight=25)
    style.configure("Nutrition.DB.Treeview.Heading", foreground=p["text"],
                    background=p["tree_heading"], padding=(5, 6),
                    font=(UI_FONT, 10, "bold"))
    style.map("Nutrition.DB.Treeview",
              foreground=[("selected", "#FFFFFF")],
              background=[("selected", p["tree_select"])])
    style.map("Nutrition.DB.Treeview.Heading",
              foreground=[("active", p["text"])],
              background=[("active", p["tree_heading"])])
    return p

def nutrition_label_style(status):
    """Map nutrient-state semantics to accessible ttk label colors."""
    return {
        "success": "Nutrition.Success.TLabel", "warning": "Nutrition.Warning.TLabel",
        "info": "Nutrition.Info.TLabel", "danger": "Nutrition.Danger.TLabel",
    }.get(status, "Nutrition.Value.TLabel")
