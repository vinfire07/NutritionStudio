"""Meal-row widgets and callbacks; journal records live in nutrition_studio.domain.state."""
import tkinter as tk
import ttkbootstrap as ttk
import ttkbootstrap as tb
from nutrition_studio.ui.appearance import UI_FONT, UI_MEAL_ROW_PAD
from nutrition_studio.domain.metrics import MACROS, NUTRIENT_BY_KEY
from nutrition_studio.ui.widgets import HoverHelp, popup_geometry
from nutrition_studio.domain.state import MealRowState
from nutrition_studio.domain.custom_food import is_custom_food


class MealRowBindings(dict):
    """Compatibility keys delegate record metadata to a plain row model."""
    STATE_KEYS = {"_snapshot": "snapshot", "_nutrients": "nutrients",
                  "_loaded_identity": "loaded_identity", "_committed": "committed",
                  "_edit_before": "edit_before"}

    def __init__(self):
        super().__init__()
        self.state = MealRowState()

    def __getitem__(self, key):
        if key in self.STATE_KEYS:
            return getattr(self.state, self.STATE_KEYS[key])
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        if key in self.STATE_KEYS:
            setattr(self.state, self.STATE_KEYS[key], value)
        else:
            super().__setitem__(key, value)

    def __contains__(self, key):
        return key in self.STATE_KEYS or super().__contains__(key)

    def get(self, key, default=None):
        return self[key] if key in self else default

    def update(self, values=(), **keywords):
        for key, value in dict(values, **keywords).items():
            self[key] = value


class MealRowController:
    """Own one row's controls, editing actions, and autocomplete lifecycle."""


    def __init__(self, app, container, meal_name, row_idx):
        self.app = app
        self.container = container
        self.meal_name = meal_name
        self.row_idx = row_idx
        self.row_vars = MealRowBindings()
        for key in ['food', 'amount'] + MACROS:
            default_val = '--' if key not in ['food', 'amount'] else ''
            self.row_vars[key] = tk.StringVar(value=default_val)
        self.row_vars['amount_disp'] = tk.StringVar(value='')
        self.row_vars['_snapshot'] = None
        self.row_vars['_nutrients'] = {key: None for key in MACROS}
        self.row_vars['_suspend_calc'] = False
        self.row_vars['_grid_row'] = self.row_idx
        self.row_vars['_committed'] = False
        self.row_vars['_edit_before'] = None
        self.row_vars['error'] = tk.StringVar(value='')
        self.app.row_data[self.meal_name].append(self.row_vars)
        self.app.journal_state.rows[self.meal_name].append(self.row_vars.state)
        self.row_vars["_controller"] = self
        self.row_vars['_calculate_macros'] = self.calculate_macros
        self.row_vars['food'].trace_add('write', self.calculate_macros)
        self.row_vars['amount'].trace_add('write', self.calculate_macros)
        self._build_controls()
        self._bind_actions()
        self._place_controls()

    def _build_controls(self):
        self.food_entry = ttk.Entry(self.container, textvariable=self.row_vars['food'], width=24, font=(UI_FONT, 11))
        self.amount_entry = ttk.Entry(self.container, textvariable=self.row_vars['amount'], width=8,
            validate='key', validatecommand=self.app.vcmd_float, justify='right')
        for control in (self.food_entry, self.amount_entry):
            control.bind('<FocusIn>', lambda event: self.app._ensure_journal_visible(event.widget, self.meal_name))
        self.food_label = ttk.Label(self.container, textvariable=self.row_vars['food'], width=24, font=(UI_FONT, 11), anchor='w')
        self.amount_label = ttk.Label(self.container, textvariable=self.row_vars['amount_disp'], width=7, font=(UI_FONT, 11), anchor='e')
        self.action_frame = ttk.Frame(self.container)
        self.button_frame = ttk.Frame(self.action_frame)
        self.button_frame.pack(side='top', anchor='w')
        self.row_vars['_button_frame'] = self.button_frame
        self.entry_hint = ttk.Label(self.button_frame, text='Press Enter', style='Nutrition.Muted.TLabel', font=(UI_FONT, 10))
        self.entry_hint.pack(anchor='w')
        self.row_vars['_entry_hint'] = self.entry_hint
        self.row_vars['_error_label'] = ttk.Label(self.action_frame, textvariable=self.row_vars['error'],
            style='Nutrition.Warning.TLabel', wraplength=150, font=(UI_FONT, 10))
        actions = (
            ('save', 'outline-success', 'Save changes to this food item', 'normal'),
            ('edit', 'outline-primary', 'Edit food item or quantity', 'disabled'),
            ('distribute', 'outline-info', 'Distribute evenly across Breakfast, Lunch, and Dinner', 'disabled'),
            ('delete', 'outline-danger', 'Delete food item', 'disabled'),
            ('drag', 'outline-secondary', 'Drag to reorder within this meal', 'disabled'),
        )
        self.action_buttons = {}
        for action, color_style, hint, state in actions:
            btn = ttk.Button(self.button_frame,
                image=self.app._meal_action_icon('add' if action == 'save' else action),
                text='Save' if action == 'save' else '', compound='left',
                bootstyle=color_style, state=state, padding=(5, 4), takefocus=True)
            HoverHelp(btn, self.transfer_action_label if action == 'distribute' else hint)
            self.action_buttons[action] = btn
        self.cancel_btn = ttk.Button(self.button_frame, text='Cancel', style='Nutrition.Action.TButton')
        self.action_buttons['cancel'] = self.cancel_btn
        self.save_btn = self.action_buttons['save']
        self.edit_btn = self.action_buttons['edit']
        self.distribute_btn = self.action_buttons['distribute']
        self.delete_btn = self.action_buttons['delete']
        self.drag_btn = self.action_buttons['drag']
        self.row_vars['_action_buttons'] = self.action_buttons
        self.row_vars['_drag_handle'] = self.drag_btn
        HoverHelp(self.drag_btn, 'Drag to reorder, or focus this grip and press Up/Down')
        self.drag_btn.bind('<Up>', lambda _event: self.app._move_meal_row(self.meal_name, self.row_vars, -1))
        self.drag_btn.bind('<Down>', lambda _event: self.app._move_meal_row(self.meal_name, self.row_vars, 1))
        self.drag_btn.bind('<ButtonPress-1>', lambda e: self.app._drag_start(e, self.meal_name, self.row_vars))
        self.drag_btn.bind('<B1-Motion>', self.app._drag_motion)
        self.drag_btn.bind('<ButtonRelease-1>', self.app._drag_release)
        self.macro_labels = [ttk.Label(self.container, textvariable=self.row_vars[k], width=8, anchor='e', font=(UI_FONT, 11)) for k in MACROS]
        self.row_vars['_widgets'] = [self.food_entry, self.amount_entry, self.food_label, self.amount_label] + self.macro_labels + [self.action_frame]

    def _bind_actions(self):
        self.cancel_btn.configure(command=self.handle_cancel)
        self.amount_entry.bind('<Escape>', self.handle_cancel)
        self.row_vars['_on_cancel'] = self.handle_cancel
        self.row_vars['_on_edit'] = self.handle_edit
        self.row_vars['_on_add'] = self.handle_add
        self.save_btn.configure(command=self.handle_add)
        self.edit_btn.configure(command=self.handle_edit)
        self.distribute_btn.configure(command=lambda: self.app.transfer_food_row(self.meal_name, self.row_vars))
        self.amount_entry.bind('<Return>', self.handle_add)
        self.delete_btn.configure(command=lambda: self.app.delete_food_row(self.row_vars['_widgets'], self.meal_name, self.row_vars))
        self.food_entry.bind('<KeyRelease>', self.on_key_release)
        self.food_entry.bind('<KeyPress>', self.on_key_press)
        self.food_entry.bind('<Return>', self.handle_autocomplete_accept)
        self.food_entry.bind('<Tab>', self.handle_autocomplete_accept)
        self.food_entry.bind('<FocusOut>', self.handle_focus_out)

    def _place_controls(self):
        self.food_entry.grid(row=self.row_idx, column=0, sticky='we', padx=2, pady=UI_MEAL_ROW_PAD)
        self.amount_entry.grid(row=self.row_idx, column=1, sticky='we', padx=2, pady=UI_MEAL_ROW_PAD)
        for i, widget in enumerate(self.macro_labels, start=2):
            widget.grid(row=self.row_idx, column=i, sticky='we', padx=2, pady=UI_MEAL_ROW_PAD)
        self.action_frame.grid(row=self.row_idx, column=7, sticky='w', padx=(10, 2), pady=UI_MEAL_ROW_PAD)
        if self.app._zoom_percent != 100:
            for widget in self.row_vars['_widgets'] + list(self.action_buttons.values()) + [self.entry_hint]:
                self.app._zoom_widget(widget)
        for widget in (self.food_entry, self.amount_entry, *self.action_buttons.values()):
            widget.bind('<Configure>', lambda _event: self.app._schedule_meal_row_layout(self.container, self.row_vars), add='+')
        self.app._schedule_meal_row_layout(self.container, self.row_vars)


    def calculate_macros(self, *args):
        if self.row_vars.get("_suspend_calc"):
            return
        model = self.row_vars.state
        previous_food = model.food
        model.set_draft(self.row_vars["food"].get(), self.row_vars["amount"].get())
        self.app._mark_unsaved()
        self.row_vars["amount_disp"].set(model.preview(self.app.food_db))
        for key in MACROS:
            value = model.nutrients[key]
            decimals = NUTRIENT_BY_KEY[key].decimals
            self.row_vars[key].set(f"{value:.{decimals}f}" if value is not None else "--")
        self.app.update_all_totals(self.meal_name)
        if model.committed and model.edit_before is None and model.food != previous_food and not self.app._is_loading:
            self.app._refresh_food_transfer_actions()

    def transfer_action_label(self):
        if self.row_vars.get('_transfer_action') == 'consolidate':
            return f'Consolidate here: combine matching food from all meals in {self.meal_name}'
        return 'Distribute evenly across Breakfast, Lunch, and Dinner'

    def set_transfer_action(self, consolidate):
        action = 'consolidate' if consolidate else 'distribute'
        if self.row_vars.get('_transfer_action') != action:
            self.row_vars['_transfer_action'] = action
            self.distribute_btn.configure(image=self.app._meal_action_icon(action))


    def show_cell(self, widget, column):
        widget.grid(row=self.row_idx, column=column, sticky='we', padx=2, pady=UI_MEAL_ROW_PAD)
        if self.app._zoom_percent != 100:
            self.app._zoom_widget(widget)


    def show_action(self, button, trailing_gap=True):
        button.pack(side='left', padx=(0, 3) if trailing_gap else 0)
        if self.app._zoom_percent != 100:
            self.app._zoom_widget(button)


    def show_saved_actions(self):
        self.entry_hint.pack_forget()
        self.save_btn.pack_forget()
        self.cancel_btn.pack_forget()
        self.show_action(self.edit_btn)
        self.show_action(self.distribute_btn)
        self.show_action(self.delete_btn)
        self.show_action(self.drag_btn)
        self.edit_btn.configure(state='normal')
        self.distribute_btn.configure(state='normal')
        self.delete_btn.configure(state='normal')
        self.drag_btn.configure(state='normal')

    def apply_date_permissions(self, can_edit):
        """Lock/unlock existing controls without replacing a row or its draft."""
        self._date_editable = can_edit
        model = self.row_vars.state
        is_blank = not model.committed and not (
            self.row_vars['food'].get().strip() or self.row_vars['amount'].get().strip())
        hidden = getattr(self, '_date_hidden_widgets', [])
        if not can_edit and is_blank and not hidden:
            self._date_hidden_widgets = [widget for widget in self.row_vars['_widgets']
                                         if widget.winfo_manager() == 'grid']
            for widget in self._date_hidden_widgets:
                widget.grid_remove()
            self.app._release_meal_row_layout(self.container, self.row_vars)
        elif can_edit and hidden:
            for widget in hidden:
                widget.grid()
            self._date_hidden_widgets = []
            self.app._schedule_meal_row_layout(self.container, self.row_vars)
        state = 'normal' if can_edit else 'disabled'
        self.food_entry.configure(state=state)
        self.amount_entry.configure(state=state)
        for action, button in self.action_buttons.items():
            saved_action = action in ('edit', 'distribute', 'delete', 'drag')
            available = not saved_action or (model.committed and model.edit_before is None)
            button.configure(state='normal' if can_edit and available else 'disabled')

    def _interaction_blocked(self):
        # A disabled entry can retain focus and still receive custom bindings.
        return self.app._operation_busy() or (
            not self.app._is_loading and not getattr(self, '_date_editable', True))


    def handle_add(self, *args, persist=True, focus_next=True):
        # Internal navigation/export completion may finish an overnight draft;
        # direct Enter/Save must respect the displayed historical lock.
        if self.app._operation_busy() or (persist and self._interaction_blocked()):
            return 'break'
        if not self.app._is_loading and (not self.app._validate_meal_row(self.row_vars)):
            return 'break'
        if self.row_vars['food'].get().strip() and self.row_vars['amount'].get().strip():
            self.food_entry.grid_remove()
            self.amount_entry.grid_remove()
            self.show_cell(self.food_label, 0)
            self.show_cell(self.amount_label, 1)
            self.row_vars.state.commit()
            self.show_saved_actions()
            new_widget = self.app.add_food_row(self.container, self.meal_name)
            if not self.app._is_loading:
                self.app._refresh_food_transfer_actions()
            if new_widget and not self.app._is_loading and focus_next:
                new_widget.focus_set()
            if persist:
                self.app.save_temp_data_silent()
        return 'break'


    def handle_edit(self, *args):
        if self._interaction_blocked():
            return 'break'
        if is_custom_food(self.row_vars.get('_snapshot')):
            self.app.open_custom_food(self.meal_name, self.row_vars)
            return 'break'
        model = self.row_vars.state
        model.set_draft(self.row_vars["food"].get(), self.row_vars["amount"].get())
        model.begin_edit(self.app._meal_log_from_row(self.row_vars))
        self.food_label.grid_remove()
        self.amount_label.grid_remove()
        self.show_cell(self.food_entry, 0)
        self.show_cell(self.amount_entry, 1)
        for button in (self.edit_btn, self.distribute_btn, self.delete_btn, self.drag_btn):
            button.pack_forget()
        self.save_btn.configure(state='normal')
        self.show_action(self.save_btn)
        self.show_action(self.cancel_btn, trailing_gap=False)
        self.drag_btn.configure(state='disabled')
        self.food_entry.focus_set()
        self.food_entry.icursor(tk.END)
        return 'break'


    def handle_cancel(self, *args):
        if self._interaction_blocked():
            return 'break'
        before = self.row_vars.get('_edit_before')
        self.row_vars['_suspend_calc'] = True
        try:
            self.row_vars.state.cancel()
            self.row_vars["food"].set(self.row_vars.state.food)
            self.row_vars["amount"].set(self.row_vars.state.amount)
        finally:
            self.row_vars['_suspend_calc'] = False
        self.row_vars['error'].set('')
        self.row_vars['_error_label'].pack_forget()
        self.food_entry.configure(style='TEntry')
        self.amount_entry.configure(style='TEntry')
        self.calculate_macros()
        if before:
            self.food_entry.grid_remove()
            self.amount_entry.grid_remove()
            self.show_cell(self.food_label, 0)
            self.show_cell(self.amount_label, 1)
            self.show_saved_actions()
        self.app.save_temp_data_silent()
        return 'break'


    def refresh_autocomplete(self):
        if self._interaction_blocked():
            return
        self.app._autocomplete_search_job = None
        search_term = self.food_entry.get().strip()
        if not search_term:
            return self.app.hide_autocomplete()
        term = search_term.casefold()
        matches = self.app._food_matches(term)
        if not matches:
            return self.app.hide_autocomplete()
        if self.app.autocomplete_win and getattr(self.app, '_autocomplete_owner', None) is not self.food_entry:
            self.app.hide_autocomplete()
        if self.app.autocomplete_win is None:
            self.app.autocomplete_win = tb.Toplevel(self.food_entry)
            self.app._autocomplete_owner = self.food_entry
            self.app.autocomplete_win.wm_overrideredirect(True)
            self.app.autocomplete_win.attributes('-topmost', True)
        width = self.food_entry.winfo_width()
        height_calc = min(len(matches), 6) * round(25 * self.app._zoom_percent / 100) + 4
        x_pos = self.food_entry.winfo_rootx()
        y_pos = self.food_entry.winfo_rooty() + self.food_entry.winfo_height()
        self.app.autocomplete_win.geometry(popup_geometry(x_pos, self.food_entry.winfo_rooty(), self.food_entry.winfo_height(), max(width, round(320 * self.app._zoom_percent / 100)), height_calc, self.app.winfo_screenwidth(), self.app.winfo_screenheight()))
        if self.app.autocomplete_lb is None:
            self.app.autocomplete_lb = tk.Listbox(self.app.autocomplete_win, font=self.app._popup_font(), relief='solid', borderwidth=1, selectbackground='#0f3460', selectforeground='#ffffff', activestyle='none')
            self.app.autocomplete_lb.pack(fill='both', expand=True)
        colors = tb.Style().colors
        self.app.autocomplete_lb.configure(font=self.app._popup_font(), background=colors.inputbg, foreground=colors.inputfg, selectbackground=colors.selectbg, selectforeground=colors.selectfg)
        self.app.autocomplete_lb.delete(0, tk.END)
        self.app._autocomplete_matches = matches
        for match in matches:
            info = self.app.food_db[match]
            cue = ' · auto-add' if info.get('has_default') else ''
            self.app.autocomplete_lb.insert(tk.END, f"{match}  ·  {info['base_amount']:g}{info['unit']} · {info['cals']:g} kcal{cue}")
        self.app.autocomplete_lb.selection_set(0)

        self.app.autocomplete_lb.bind('<ButtonRelease-1>', self.select_autocomplete_item)

    def _apply_food_selection(self, selection, *, move_caret=True):
        self.row_vars['food'].set(selection)
        self.app.hide_autocomplete()
        food_info = self.app.food_db[selection]
        if food_info.get('has_default'):
            base_amount = food_info['base_amount']
            amount = f'{int(base_amount)}' if base_amount.is_integer() else str(base_amount)
            self.row_vars['amount'].set(amount)
            self.container.update_idletasks()
            self.handle_add()
        else:
            self.amount_entry.focus_set()
            if move_caret:
                self.food_entry.icursor(tk.END)

    def select_autocomplete_item(self, event=None):
        if self._interaction_blocked():
            return 'break'
        if not self.app.autocomplete_lb.curselection():
            return
        selection = self.app._autocomplete_matches[self.app.autocomplete_lb.curselection()[0]]
        self._apply_food_selection(selection)


    def on_key_release(self, event):
        if self._interaction_blocked():
            return 'break'
        if event.keysym in ('Up', 'Down', 'Return', 'Tab', 'Escape', 'Shift_L', 'Shift_R', 'Caps_Lock', 'Control_L', 'Alt_L', 'Alt_R'):
            return
        if self.app._autocomplete_search_job is not None:
            self.app.after_cancel(self.app._autocomplete_search_job)
        self.app._autocomplete_search_job = self.app.after(100, self.refresh_autocomplete)


    def on_key_press(self, event):
        if self._interaction_blocked():
            return 'break'
        if event.keysym == 'Escape':
            if self.app.autocomplete_win is not None or self.app._autocomplete_search_job is not None:
                self.app.hide_autocomplete()
                return 'break'
            return self.handle_cancel()
        if not self.app.autocomplete_lb:
            return None
        if event.keysym == 'Down':
            sel = self.app.autocomplete_lb.curselection()
            idx = sel[0] if sel else -1
            if idx >= 0:
                self.app.autocomplete_lb.selection_clear(idx)
            next_idx = min(self.app.autocomplete_lb.size() - 1, idx + 1)
            self.app.autocomplete_lb.selection_set(next_idx)
            self.app.autocomplete_lb.see(next_idx)
            return 'break'
        elif event.keysym == 'Up':
            sel = self.app.autocomplete_lb.curselection()
            if sel and sel[0] > 0:
                idx = sel[0]
                self.app.autocomplete_lb.selection_clear(idx)
                self.app.autocomplete_lb.selection_set(idx - 1)
                self.app.autocomplete_lb.see(idx - 1)
            return 'break'
        elif event.keysym == 'Escape':
            self.app.hide_autocomplete()
            return 'break'
        return None


    def handle_autocomplete_accept(self, event):
        if self._interaction_blocked():
            return 'break'
        if event.keysym == 'Tab' and getattr(event, 'state', 0) & 1:
            self.app.hide_autocomplete()
            return None
        if self.app._autocomplete_search_job is not None:
            self.app.after_cancel(self.app._autocomplete_search_job)
            self.refresh_autocomplete()
        if self.app.autocomplete_lb and self.app.autocomplete_lb.size() > 0:
            selections = self.app.autocomplete_lb.curselection() or [0]
            self._apply_food_selection(self.app._autocomplete_matches[selections[0]])
        elif (term := self.food_entry.get().strip()) in self.app.food_db:
            self._apply_food_selection(term, move_caret=False)
        else:
            return None if event.keysym == 'Tab' else 'break'
        return 'break'


    def handle_focus_out(self, event):

        def hide_if_still_outside():
            if getattr(self.app, '_autocomplete_owner', None) is self.food_entry and self.app.focus_get() is not self.food_entry:
                self.app.hide_autocomplete()
        self.app.after(150, hide_if_still_outside)
