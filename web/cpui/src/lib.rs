use std::cell::RefCell;

use cpui::{App, Appearance, Color, FontSpec, Options, Theme, Ui, Waker};
use js_sys::Function;
use serde_json::{Value, json};
use wasm_bindgen::prelude::*;

thread_local! {
    static STATE: RefCell<Value> = RefCell::default();
    static WAKE: RefCell<Option<Waker>> = const { RefCell::new(None) };
}

#[wasm_bindgen]
pub fn snapshot(json: &str) -> Result<(), JsError> {
    let state = serde_json::from_str(json)?;
    STATE.with_borrow_mut(|s| *s = state);
    WAKE.with_borrow(|w| {
        if let Some(w) = w {
            w.wake();
        }
    });
    Ok(())
}

struct Controls {
    dispatch: Function,
    brief: String,
    selected: usize,
    tab: u8,
    edit: Option<(String, String, String)>,
    answers: std::collections::HashMap<String, String>,
}

fn label(v: &Value) -> &str {
    v.as_str().unwrap_or("")
}
fn rows(v: &Value) -> &[Value] {
    v.as_array().map(Vec::as_slice).unwrap_or_default()
}

impl Controls {
    fn send(&self, action: Value) {
        self.dispatch
            .call1(&JsValue::NULL, &action.to_string().into())
            .expect("dispatch action");
    }

    fn panel(&mut self, ui: &mut Ui<'_>, s: &Value) {
        let busy = s["running"] == true || s["pending"] == true;
        if s["id"].is_null() {
            ui.heading("Design brief");
            ui.text("Describe the part, its dimensions and any fit requirements.")
                .muted();
            ui.textarea(&mut self.brief).w_fill();
            if ui
                .button("Decompose brief")
                .primary()
                .disabled(busy || self.brief.trim().is_empty())
                .clicked()
            {
                self.send(json!(["create", self.brief.trim()]));
            }
            ui.separator();
            ui.sidebar_label("Example briefs");
            for (name, brief) in [
                ("Hex-head bolt · M10 × 50", "M10x50 六角头螺栓 8.8 级"),
                (
                    "Counterbored block · 100 × 60",
                    "100x60x20 mm mounting block with four M6 counterbores",
                ),
            ] {
                if ui.button(name).clicked() {
                    self.brief = brief.into();
                }
            }
            return;
        }
        ui.tabs(&mut self.tab, &[(0, "Review"), (1, "Parts & dimensions")])
            .line();
        let parts = rows(&s["design"]["parts"]);
        if self.tab == 1 {
            ui.heading("Assembly");
            for (i, p) in parts.iter().enumerate() {
                if ui
                    .sidebar_item(&mut self.selected, i, label(&p["name"]))
                    .clicked()
                {
                    self.edit = None;
                }
            }
            if let Some(p) = parts.get(self.selected) {
                ui.separator();
                ui.heading("Parameters");
                ui.text(label(&p["name"])).muted();
                for param in rows(&p["params"]) {
                    let value = &param["value"];
                    let display = if value.is_null() {
                        "—".into()
                    } else if let Some(s) = value.as_str() {
                        s.to_owned()
                    } else {
                        value.to_string()
                    };
                    ui.separator();
                    ui.text(label(&param["label"])).muted();
                    ui.text(format!(
                        "{} {} · {}",
                        display,
                        label(&param["unit"]),
                        label(&param["source"])
                    ))
                    .mono();
                    if p["kind"] != "custom" {
                        continue;
                    }
                    if ui
                        .button("Edit value")
                        .ghost()
                        .small()
                        .disabled(busy)
                        .clicked()
                    {
                        self.edit = Some((
                            label(&p["id"]).into(),
                            label(&param["name"]).into(),
                            if value.is_null() {
                                String::new()
                            } else {
                                display
                            },
                        ));
                    }
                    if let Some((part, key, value)) = &mut self.edit
                        && key == label(&param["name"])
                        && part == label(&p["id"])
                    {
                        ui.text_input(value).w_fill();
                        if ui
                            .button("Apply value")
                            .disabled(busy || value.trim().is_empty())
                            .clicked()
                        {
                            let action = json!(["param", part, key, value.trim()]);
                            self.send(action);
                            self.edit = None;
                        }
                    }
                }
            }
            return;
        }
        ui.separator();
        if let [part] = parts {
            for param in rows(&part["params"])
                .iter()
                .filter(|p| matches!(label(&p["name"]), "size" | "length_mm"))
            {
                ui.row().w_fill().justify_between().children(|ui| {
                    ui.text(label(&param["label"])).muted();
                    let value = &param["value"];
                    ui.text(format!(
                        "{} {}",
                        value
                            .as_str()
                            .map(str::to_owned)
                            .unwrap_or_else(|| value.to_string()),
                        label(&param["unit"])
                    ))
                    .mono();
                });
                ui.separator();
            }
        }
        ui.heading("Build review");
        ui.text(label(&s["prompt"])).muted();
        for gap in rows(&s["gaps"]).iter().filter(|g| g["required"] == true) {
            ui.text(label(&gap["message"])).muted();
        }
        for q in rows(&s["questions"]) {
            ui.text(label(&q["text"]));
            for opt in rows(&q["options"]) {
                if ui.button(label(&opt["label"])).disabled(busy).clicked() {
                    self.send(json!(["answer", q["id"], opt["value"]]));
                }
            }
            if q["allowOther"] == true {
                let draft = self.answers.entry(label(&q["id"]).into()).or_default();
                ui.text_input(draft).placeholder("Other answer").w_fill();
                if ui
                    .button("Submit answer")
                    .disabled(busy || draft.trim().is_empty())
                    .clicked()
                {
                    let action = json!(["answer", q["id"], draft.trim()]);
                    self.send(action);
                }
            }
        }
        let blocked = rows(&s["gaps"]).iter().any(|g| g["required"] == true);
        if ui
            .button("Build model")
            .primary()
            .disabled(busy || blocked || parts.is_empty())
            .clicked()
        {
            self.send(json!(["build"]));
        }
        let checks = rows(&s["build"]["checks"]);
        if !checks.is_empty() {
            ui.collapsible("Check details").children(|ui| {
                for check in checks {
                    ui.text(format!(
                        "{} · {}",
                        label(&check["status"]),
                        label(&check["message"])
                    ));
                }
            });
        }
    }
}

impl App for Controls {
    fn ui(&mut self, ui: &mut Ui<'_>) {
        WAKE.with_borrow_mut(|w| {
            w.get_or_insert_with(|| ui.waker());
        });
        ui.scroll().fill().children(|ui| {
            ui.column()
                .p(18)
                .gap(8)
                .w_fill()
                .children(|ui| STATE.with_borrow(|s| self.panel(ui, s)));
        });
    }
}

#[wasm_bindgen]
pub fn start(dispatch: Function) -> Result<(), JsError> {
    let theme = Theme {
        background: Color::hex(0),
        surface: Color::hex(0x141416),
        secondary: Color::hex(0x222224),
        accent: Color::hex(0xf5f5f5),
        accent_hover: Color::hex(0xe1e1e1),
        accent_active: Color::hex(0xc8c8ca),
        accent_foreground: Color::hex(0x101012),
        ring: Color::hex(0xc8c8ca),
        ..Theme::dark()
    };
    let options = Options::new("ForgeSpec")
        .themes(theme, theme)
        .appearance(Appearance::Dark)
        .canvas("controls")
        .mono_font(FontSpec::Bytes(include_bytes!(
            "../fonts/GeistMono-Regular.ttf"
        )))
        .font(FontSpec::Bytes(include_bytes!(
            "../fonts/Inter-Regular.ttf"
        )))
        .font(FontSpec::Bytes(include_bytes!("../fonts/InspectorSC.otf")));
    cpui::run(
        options,
        Controls {
            dispatch,
            brief: "100x60x20 mm mounting block with four M6 counterbores".into(),
            selected: 0,
            tab: 0,
            edit: None,
            answers: Default::default(),
        },
    )
    .map_err(|e| JsError::new(&e.to_string()))
}
