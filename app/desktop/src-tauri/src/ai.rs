//! Your own AI: Claude with your own key, or a model running on your own computer in Ollama or LM Studio.
//!
//! Flow: the AI window saves a provider, its address and its model (settings.json, no secret) and a key or token
//! (the computer's protected store, never a file or a log); Try it lists the provider's models and sorts the answer
//! into running, not running, wants a token or no model; Ask sends words and an optional picture, and for a form
//! a JSON schema, and returns the answer. Every call leaves from here, never from the page.
//! Works with: lib.rs (the commands), updates.rs (settings.json), shell.js and index.html (the AI window).

use crate::updates::Paths;
use serde_json::{json, Value};
use std::net::IpAddr;
use std::time::Duration;

/// The providers the AI window offers, by the id the page and settings.json use.
pub const PROVIDERS: [&str; 3] = ["claude", "ollama", "lmstudio"];
/// The address each local program answers on when nothing else is set, from each program's own documentation.
pub const DEFAULT_ADDRESS: [(&str, &str); 2] = [
    ("ollama", "http://127.0.0.1:11434"),
    ("lmstudio", "http://127.0.0.1:1234"),
];
/// The name the computer's protected store files every secret of this app under.
const SERVICE: &str = "Amazing3D";
/// How long a model list may take before the provider counts as not running.
const LIST_WAIT: Duration = Duration::from_secs(6);
/// How long one answer may take: a local model on a home graphics card can take minutes for a picture.
const ASK_WAIT: Duration = Duration::from_secs(600);
/// The most words an answer may run to, in tokens.
const MAX_TOKENS: i64 = 16_000;

/// Which provider is in use, its address and model, and whether a secret is saved for each (never the secret).
pub fn state(paths: &Paths) -> Value {
    let s = paths.settings();
    let ai = &s["ai"];
    let mut out = json!({
        "provider": provider_of(ai),
        "otherComputers": ai["otherComputers"].as_bool().unwrap_or(false),
        "providers": {}
    });
    for p in PROVIDERS {
        out["providers"][p] = json!({
            "address": address_of(ai, p),
            "model": ai["model"][p].as_str().unwrap_or(""),
            "secret": secret_saved(p),
        });
    }
    out
}

/// The saved provider, or Claude when none is saved yet.
fn provider_of(ai: &Value) -> String {
    let p = ai["provider"].as_str().unwrap_or("claude");
    if PROVIDERS.contains(&p) {
        p.to_string()
    } else {
        "claude".into()
    }
}

/// The saved address of a local program, or its usual one.
fn address_of(ai: &Value, provider: &str) -> String {
    if let Some(a) = ai["address"][provider].as_str().filter(|a| !a.trim().is_empty()) {
        return a.trim().trim_end_matches('/').to_string();
    }
    DEFAULT_ADDRESS
        .iter()
        .find(|(p, _)| *p == provider)
        .map(|(_, a)| a.to_string())
        .unwrap_or_default()
}

/// Saves the provider, the address and model of one provider and the other-computers switch, after checking them.
pub fn save(paths: &Paths, provider: &str, address: &str, model: &str, other: bool) -> Result<(), String> {
    if !PROVIDERS.contains(&provider) {
        return Err("Pick Claude, Ollama or LM Studio.".into());
    }
    let address = address.trim().trim_end_matches('/').to_string();
    if provider != "claude" && !address.is_empty() {
        allowed(&address, other)?;
    }
    if model.len() > 200 || model.chars().any(|c| c.is_control()) {
        return Err("That model name is not one a provider gives.".into());
    }
    paths.change_settings(|s| {
        if !s["ai"].is_object() {
            s["ai"] = json!({});
        }
        s["ai"]["provider"] = json!(provider);
        s["ai"]["otherComputers"] = json!(other);
        if provider != "claude" {
            if !s["ai"]["address"].is_object() {
                s["ai"]["address"] = json!({});
            }
            s["ai"]["address"][provider] = json!(address);
        }
        if !s["ai"]["model"].is_object() {
            s["ai"]["model"] = json!({});
        }
        s["ai"]["model"][provider] = json!(model);
    })
}

/// Says whether an address may be called: this computer or a home network always (plain http is fine there, as the
/// local programs serve it), another computer only when the person turned that on, and then only over https.
pub fn allowed(address: &str, other: bool) -> Result<reqwest::Url, String> {
    let url = reqwest::Url::parse(address).map_err(|_| "Write the address as http://127.0.0.1:11434.".to_string())?;
    if !matches!(url.scheme(), "http" | "https") {
        return Err("The address must start with http:// or https://.".into());
    }
    if !url.username().is_empty() || url.password().is_some() {
        return Err("Leave names and passwords out of the address: put a token in the token box.".into());
    }
    let host = url.host_str().unwrap_or("").trim_matches(['[', ']']);
    if host.is_empty() {
        return Err("The address has no computer in it.".into());
    }
    if host.eq_ignore_ascii_case("localhost") || host.parse::<IpAddr>().map(home).unwrap_or(false) {
        return Ok(url);
    }
    if !other {
        return Err("That address is another computer. Tick \"Allow another computer\" to use it.".into());
    }
    if url.scheme() != "https" {
        return Err("Another computer must be reached over https://, so the token is not sent in the open.".into());
    }
    Ok(url)
}

/// True for this computer's own addresses and the home network ranges (10, 172.16 to 31, 192.168, link-local, and
/// their IPv6 kin), where Ollama, LM Studio and a WSL machine on the same computer answer.
fn home(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(v) => v.is_loopback() || v.is_private() || v.is_link_local(),
        IpAddr::V6(v) => {
            v.is_loopback() || (v.segments()[0] & 0xfe00) == 0xfc00 || (v.segments()[0] & 0xffc0) == 0xfe80
        }
    }
}

// ---- the secret: the computer's protected store (Windows Credential Manager, the macOS keychain, the Linux secret
// service), opened once ----

/// Opens the computer's protected store once, for every secret this app keeps.
fn store() -> Result<(), String> {
    static OPEN: std::sync::OnceLock<Result<(), String>> = std::sync::OnceLock::new();
    OPEN.get_or_init(|| {
        #[cfg(target_os = "windows")]
        let s = windows_native_keyring_store::Store::new();
        #[cfg(target_os = "macos")]
        let s = apple_native_keyring_store::keychain::Store::new();
        #[cfg(target_os = "linux")]
        let s = zbus_secret_service_keyring_store::Store::new();
        let s = s.map_err(|e| format!("This computer's protected store could not be opened: {e}"))?;
        keyring_core::set_default_store(s);
        Ok(())
    })
    .clone()
}

/// The protected store's entry for one provider's secret.
fn entry(provider: &str) -> Result<keyring_core::Entry, String> {
    store()?;
    keyring_core::Entry::new(SERVICE, &format!("ai-{provider}")).map_err(|e| e.to_string())
}

/// Keeps a provider's key or token in the protected store; an empty one removes it.
pub fn set_secret(provider: &str, secret: &str) -> Result<(), String> {
    if !PROVIDERS.contains(&provider) {
        return Err("unknown provider".into());
    }
    let secret = secret.trim();
    let e = entry(provider)?;
    if secret.is_empty() {
        return match e.delete_credential() {
            Ok(()) | Err(keyring_core::Error::NoEntry) => Ok(()),
            Err(err) => Err(err.to_string()),
        };
    }
    if secret.len() > 4096 || secret.chars().any(|c| c.is_control() || c == ' ') {
        return Err("That does not look like a key or token: paste it again without spaces.".into());
    }
    e.set_password(secret).map_err(|err| err.to_string())
}

/// A provider's saved key or token, if there is one.
fn secret(provider: &str) -> Option<String> {
    entry(provider).ok()?.get_password().ok().filter(|s| !s.is_empty())
}

/// Whether a provider has a saved key or token.
fn secret_saved(provider: &str) -> bool {
    secret(provider).is_some()
}

// ---- Try it and Ask ----

/// What the person asks: words, an optional picture (base64 with its type) and an optional JSON schema for a form.
#[derive(serde::Deserialize)]
pub struct Question {
    /// The words of the question.
    pub text: String,
    /// A picture as base64, without the data: prefix.
    #[serde(default)]
    pub image: Option<String>,
    /// The picture's type: image/png, image/jpeg, image/webp or image/gif.
    #[serde(default)]
    pub image_type: Option<String>,
    /// A JSON schema the answer must fill, for a form answer.
    #[serde(default)]
    pub schema: Option<Value>,
}

/// The settings a call needs: provider, address, model, secret and whether other computers are allowed.
pub struct Use {
    provider: String,
    address: String,
    model: String,
    secret: Option<String>,
    other: bool,
}

/// Reads what a call needs from the settings and the protected store (it can wait on the store: call it off the
/// async threads).
pub fn using(paths: &Paths) -> Use {
    let s = paths.settings();
    let ai = &s["ai"];
    let provider = provider_of(ai);
    Use {
        address: address_of(ai, &provider),
        model: ai["model"][provider.as_str()].as_str().unwrap_or("").to_string(),
        secret: secret(&provider),
        other: ai["otherComputers"].as_bool().unwrap_or(false),
        provider,
    }
}

/// Lists the provider's models and says how it stands: ok, not_running, wants_token, no_model or a fault.
pub async fn try_it(u: Use) -> Value {
    if u.provider == "claude" {
        return try_claude(&u).await;
    }
    let url = match allowed(&u.address, u.other) {
        Ok(url) => url,
        Err(e) => return json!({ "state": "bad_address", "say": e }),
    };
    let models = match url.join("v1/models") {
        Ok(m) => m,
        Err(e) => return json!({ "state": "bad_address", "say": e.to_string() }),
    };
    let name = if u.provider == "ollama" { "Ollama" } else { "LM Studio" };
    let mut rq = client(LIST_WAIT).get(models);
    if let Some(t) = &u.secret {
        rq = rq.bearer_auth(t);
    }
    let r = match rq.send().await {
        Ok(r) => r,
        Err(e) => {
            return json!({ "state": "not_running", "say": format!("{name} did not answer at {}. Start it (and its server), \
            or check the address. ({})", u.address, short(&e.to_string())) })
        }
    };
    let code = r.status().as_u16();
    if code == 401 || code == 403 {
        let say = if u.secret.is_some() {
            format!("{name} turned the saved token down. Copy a new one from {name} and save it.")
        } else {
            format!("{name} wants a token. Copy it from {name}'s server settings into the token box and save it.")
        };
        return json!({ "state": "wants_token", "say": say });
    }
    if !r.status().is_success() {
        return json!({ "state": "fault", "say": format!("{name} answered {code} at {}: is this its address?", u.address) });
    }
    let list: Value = r.json().await.unwrap_or(Value::Null);
    let ids: Vec<String> = list["data"]
        .as_array()
        .map(|a| a.iter().filter_map(|m| m["id"].as_str().map(String::from)).collect())
        .unwrap_or_default();
    if ids.is_empty() {
        let how = if u.provider == "ollama" {
            "Get one first, for example with: ollama pull gemma3"
        } else {
            "Download one in LM Studio's Discover tab first"
        };
        return json!({ "state": "no_model", "say": format!("{name} is running but has no model. {how}."), "models": [] });
    }
    json!({ "state": "ok", "say": format!("{name} is running with {} model{}.", ids.len(), if ids.len() == 1 { "" } else { "s" }),
        "models": ids })
}

/// Claude's Try it: the key's model list (free, no answer is paid for).
async fn try_claude(u: &Use) -> Value {
    let Some(key) = &u.secret else {
        return json!({ "state": "wants_token", "say": "Paste your Claude API key (from platform.claude.com, API keys) and save it." });
    };
    let client = match anthropic::Client::new(key.clone()) {
        Ok(c) => c,
        Err(e) => return json!({ "state": "fault", "say": short(&e.to_string()) }),
    };
    match client
        .models()
        .list(anthropic::types::models::ModelListParams::new())
        .await
    {
        Ok(page) => {
            let ids: Vec<String> = page.data.iter().map(|m| m.id.clone()).collect();
            json!({ "state": "ok", "say": "Your key works.", "models": ids })
        }
        Err(e) => {
            let t = e.to_string();
            if t.contains("401") || t.contains("authentication") {
                json!({ "state": "wants_token", "say": "Claude turned this key down. Paste a working key and save it." })
            } else {
                json!({ "state": "not_running", "say": format!("Claude could not be reached: {}", short(&t)) })
            }
        }
    }
}

/// Sends one question to the provider in use and returns its answer as text (a form answer is JSON text).
pub async fn ask(u: Use, q: Question) -> Result<Value, String> {
    if q.text.trim().is_empty() {
        return Err("Write a question first.".into());
    }
    if let Some(t) = &q.image_type {
        if !matches!(t.as_str(), "image/png" | "image/jpeg" | "image/webp" | "image/gif") {
            return Err("Use a PNG, JPEG, WebP or GIF picture.".into());
        }
    }
    let started = std::time::Instant::now();
    let text = if u.provider == "claude" {
        ask_claude(&u, &q).await?
    } else {
        ask_local(&u, &q).await?
    };
    Ok(json!({ "answer": text, "seconds": started.elapsed().as_secs_f64(), "provider": u.provider, "model": u.model }))
}

/// Asks Ollama or LM Studio through their OpenAI-style chat endpoint.
async fn ask_local(u: &Use, q: &Question) -> Result<String, String> {
    if u.model.is_empty() {
        return Err("Pick a model first: press Try it, then choose one.".into());
    }
    let url = allowed(&u.address, u.other)?
        .join("v1/chat/completions")
        .map_err(|e| e.to_string())?;
    let mut content = vec![json!({ "type": "text", "text": q.text })];
    if let (Some(img), Some(t)) = (&q.image, &q.image_type) {
        content.push(json!({ "type": "image_url", "image_url": { "url": format!("data:{t};base64,{img}") } }));
    }
    let mut body = json!({ "model": u.model, "messages": [{ "role": "user", "content": content }], "stream": false });
    if let Some(schema) = &q.schema {
        body["response_format"] =
            json!({ "type": "json_schema", "json_schema": { "name": "form", "strict": true, "schema": schema } });
    }
    let mut rq = client(ASK_WAIT).post(url).json(&body);
    if let Some(t) = &u.secret {
        rq = rq.bearer_auth(t);
    }
    let r = rq
        .send()
        .await
        .map_err(|e| format!("No answer: {}", short(&e.to_string())))?;
    let code = r.status().as_u16();
    let v: Value = r.json().await.unwrap_or(Value::Null);
    if code == 401 || code == 403 {
        return Err("The program wants a token: save it in the token box.".into());
    }
    if !(200..300).contains(&code) {
        let why = v["error"]["message"]
            .as_str()
            .or(v["error"].as_str())
            .unwrap_or("no reason given");
        return Err(format!("The program answered {code}: {}", short(why)));
    }
    v["choices"][0]["message"]["content"]
        .as_str()
        .map(String::from)
        .ok_or_else(|| "The answer was empty.".to_string())
}

/// Asks Claude with the person's key: Opus 5.6, adaptive thinking, and Anthropic's own fallback when a model declines.
async fn ask_claude(u: &Use, q: &Question) -> Result<String, String> {
    use anthropic::types::beta::messages::{
        BetaContentBlockParam, BetaFallbacksParam, BetaImageBlockParamSource, BetaJsonOutputFormat, BetaMessageParam,
        BetaOutputConfig, BetaStopReason, BetaThinkingConfigParam, MessageCreateParams,
    };
    use anthropic::types::beta::AnthropicBeta;
    let key = u.secret.clone().ok_or("Paste your Claude API key and save it first.")?;
    let client = anthropic::Client::new(key).map_err(|e| short(&e.to_string()))?;
    let mut blocks = vec![BetaContentBlockParam::text(q.text.clone())];
    if let (Some(img), Some(t)) = (&q.image, &q.image_type) {
        blocks.push(BetaContentBlockParam::image(BetaImageBlockParamSource::base64(
            img.clone(),
            anthropic::types::beta::messages::BetaBase64ImageSourceMediaType::from_raw(t.as_str()),
        )));
    }
    let model = if u.model.is_empty() {
        "claude-opus-5-6".to_string()
    } else {
        u.model.clone()
    };
    let mut config = BetaOutputConfig::new().effort(anthropic::types::beta::messages::BetaEffortLevel::Medium);
    if let Some(schema) = &q.schema {
        config = config.format(BetaJsonOutputFormat::new(schema.clone()));
    }
    let params = MessageCreateParams::new(model.as_str(), [BetaMessageParam::user(blocks)], MAX_TOKENS)
        .thinking(BetaThinkingConfigParam::adaptive())
        .output_config(config)
        .fallbacks(BetaFallbacksParam::Default)
        .betas(vec![AnthropicBeta::ServerSideFallback2026_07_01]);
    let m = tokio::time::timeout(ASK_WAIT, client.beta().messages().create(params))
        .await
        .map_err(|_| "Claude took too long to answer.".to_string())?
        .map_err(|e| format!("Claude could not answer: {}", short(&e.to_string())))?;
    match m.stop_reason {
        Some(BetaStopReason::Refusal) => Err("Claude declined to answer this one.".into()),
        Some(BetaStopReason::SchemaEnforcementFailed) => {
            Err("Claude's form answer did not fit the form: ask again.".into())
        }
        _ => Ok(m.text()),
    }
}

/// A web client that waits as long as given and follows no redirect, so a token is never carried to another address.
fn client(wait: Duration) -> reqwest::Client {
    reqwest::Client::builder()
        .timeout(wait)
        .redirect(reqwest::redirect::Policy::none())
        .build()
        .unwrap_or_default()
}

/// Cuts a fault to its first 200 characters, so a long one fits a line.
fn short(t: &str) -> String {
    t.chars().take(200).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn this_computer_and_the_home_network_pass_and_another_computer_needs_the_switch_and_https() {
        for a in [
            "http://127.0.0.1:11434",
            "http://localhost:1234",
            "http://172.28.0.1:1234",
            "http://192.168.1.20:1234",
            "http://[::1]:11434",
            "http://10.0.0.5:1234",
        ] {
            assert!(allowed(a, false).is_ok(), "{a}");
        }
        assert!(allowed("http://203.0.113.9:1234", false).is_err());
        assert!(
            allowed("http://203.0.113.9:1234", true).is_err(),
            "another computer over plain http"
        );
        assert!(allowed("https://ai.example.com", true).is_ok());
        assert!(allowed("https://ai.example.com", false).is_err());
        assert!(allowed("file:///etc/passwd", true).is_err());
        assert!(
            allowed("http://user:pw@127.0.0.1:1234", false).is_err(),
            "a password in the address"
        );
        assert!(allowed("not an address", false).is_err());
    }

    /// A stand-in for Ollama or LM Studio on this computer: answers the model list and chat with what it is told,
    /// asks for a token when given one, and keeps each request it was sent.
    fn stand_in(models: &'static str, token: Option<&'static str>) -> (String, std::sync::mpsc::Receiver<String>) {
        use std::io::{Read, Write};
        let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = format!("http://{}", l.local_addr().unwrap());
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            for s in l.incoming() {
                let mut s = s.unwrap();
                let mut buf = vec![0u8; 1 << 20];
                let mut got = Vec::new();
                loop {
                    let n = s.read(&mut buf).unwrap_or(0);
                    got.extend_from_slice(&buf[..n]);
                    let t = String::from_utf8_lossy(&got).to_string();
                    if let Some(h) = t.find("\r\n\r\n") {
                        let len = t[..h]
                            .lines()
                            .find_map(|l| {
                                l.to_ascii_lowercase()
                                    .strip_prefix("content-length:")
                                    .map(|v| v.trim().parse::<usize>().unwrap_or(0))
                            })
                            .unwrap_or(0);
                        if got.len() >= h + 4 + len || n == 0 {
                            break;
                        }
                    }
                    if n == 0 {
                        break;
                    }
                }
                let req = String::from_utf8_lossy(&got).to_string();
                tx.send(req.clone()).ok();
                let authed = token.map(|t| req.contains(&format!("Bearer {t}"))).unwrap_or(true);
                let (code, body) = if !authed {
                    ("401 Unauthorized", r#"{"error":"token"}"#.to_string())
                } else if req.starts_with("GET /v1/models") {
                    ("200 OK", format!(r#"{{"data":[{models}]}}"#))
                } else {
                    ("200 OK", r#"{"choices":[{"message":{"content":"{\"subject\":\"a ferris\",\"colours\":[\"red\"],\"count\":1}"}}]}"#.to_string())
                };
                let _ = write!(s, "HTTP/1.1 {code}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len());
            }
        });
        (addr, rx)
    }

    /// The settings a call to the stand-in uses.
    fn local(address: &str, model: &str, secret: Option<&str>) -> Use {
        Use {
            provider: "ollama".into(),
            address: address.into(),
            model: model.into(),
            secret: secret.map(String::from),
            other: false,
        }
    }

    #[test]
    fn try_it_tells_apart_running_not_running_no_model_and_wants_a_token() {
        tauri::async_runtime::block_on(async {
            let (a, _) = stand_in(r#"{"id":"gemma3"},{"id":"qwen3-vl"}"#, None);
            let r = try_it(local(&a, "", None)).await;
            assert_eq!(r["state"], "ok", "{r}");
            assert_eq!(r["models"], json!(["gemma3", "qwen3-vl"]));
            let (a, _) = stand_in("", None);
            assert_eq!(try_it(local(&a, "", None)).await["state"], "no_model");
            let (a, rx) = stand_in(r#"{"id":"m"}"#, Some("t0ken"));
            assert_eq!(try_it(local(&a, "", None)).await["state"], "wants_token");
            assert_eq!(try_it(local(&a, "", Some("t0ken"))).await["state"], "ok");
            assert!(rx
                .try_iter()
                .any(|r| r.contains("authorization: Bearer t0ken") || r.contains("Authorization: Bearer t0ken")));
            // nothing listens on a port just closed
            let free = std::net::TcpListener::bind("127.0.0.1:0")
                .unwrap()
                .local_addr()
                .unwrap();
            assert_eq!(
                try_it(local(&format!("http://{free}"), "", None)).await["state"],
                "not_running"
            );
            assert_eq!(
                try_it(local("http://203.0.113.9:1234", "", None)).await["state"],
                "bad_address"
            );
        });
    }

    #[test]
    fn ask_sends_the_words_the_picture_and_the_form_and_returns_the_answer() {
        tauri::async_runtime::block_on(async {
            let (a, rx) = stand_in(r#"{"id":"m"}"#, None);
            let q = Question {
                text: "What is in this picture?".into(),
                image: Some("iVBORw0KGgo=".into()),
                image_type: Some("image/png".into()),
                schema: Some(json!({ "type": "object" })),
            };
            let r = ask(local(&a, "m", None), q).await.unwrap();
            let form: Value = serde_json::from_str(r["answer"].as_str().unwrap()).unwrap();
            assert_eq!(form["subject"], "a ferris");
            let sent = rx.recv().unwrap();
            assert!(sent.starts_with("POST /v1/chat/completions"));
            let body: Value = serde_json::from_str(&sent[sent.find("\r\n\r\n").unwrap() + 4..]).unwrap();
            assert_eq!(body["model"], "m");
            assert_eq!(
                body["messages"][0]["content"][1]["image_url"]["url"],
                "data:image/png;base64,iVBORw0KGgo="
            );
            assert_eq!(body["response_format"]["type"], "json_schema");
            let no_model = Question {
                text: "hi".into(),
                image: None,
                image_type: None,
                schema: None,
            };
            assert!(ask(local(&a, "", None), no_model).await.is_err(), "no model picked");
            let bad = Question {
                text: "hi".into(),
                image: Some("x".into()),
                image_type: Some("text/html".into()),
                schema: None,
            };
            assert!(ask(local(&a, "m", None), bad).await.is_err(), "not a picture");
        });
    }

    #[test]
    fn the_usual_addresses_are_used_until_one_is_saved() {
        let ai = json!({});
        assert_eq!(address_of(&ai, "ollama"), "http://127.0.0.1:11434");
        assert_eq!(address_of(&ai, "lmstudio"), "http://127.0.0.1:1234");
        let ai = json!({ "address": { "lmstudio": "http://172.28.0.1:1234/" } });
        assert_eq!(address_of(&ai, "lmstudio"), "http://172.28.0.1:1234");
        assert_eq!(provider_of(&json!({ "provider": "nonsense" })), "claude");
    }
}
