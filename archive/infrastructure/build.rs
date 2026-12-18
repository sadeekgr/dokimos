// A question's trait is its folder's name, and a model's struct its file's name, in capitals at each word: fees/mod.rs
// states Fees, and by_parts.rs holds ByParts.
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

fn in_capitals_at_each_word(name: &str) -> String {
    let mut written = String::with_capacity(name.len());
    let mut word_starts = true;
    for character in name.chars() {
        if character == '_' {
            word_starts = true;
        } else if word_starts {
            written.push(character.to_ascii_uppercase());
            word_starts = false;
        } else {
            written.push(character);
        }
    }
    written
}

fn models_in(folder: &Path) -> Vec<String> {
    let mut models = Vec::new();
    for entry in fs::read_dir(folder).unwrap() {
        let path = entry.unwrap().path();
        if path.extension().and_then(std::ffi::OsStr::to_str) != Some("rs") {
            continue;
        }
        let name = path.file_stem().unwrap().to_str().unwrap().to_string();
        if name != "mod" {
            models.push(name);
        }
    }
    models.sort();
    models
}

fn code_of(question: &str, folder: &Path, models: &[String]) -> String {
    let its_trait = in_capitals_at_each_word(question);
    let mut code = format!("// Written by build.rs from the files in {}, one for each model of {question}.\n\n", folder.display());
    for model in models {
        let file = folder.join(format!("{model}.rs")).display().to_string();
        code.push_str(&format!("#[path = {file:?}]\npub mod {model};\n"));
    }
    code.push_str(&format!(
        "\nfn boxed<Each: crate::broker::models::Model + {its_trait} + 'static>(values: &crate::broker::models::Values) -> Box<dyn {its_trait}> {{\n    Box::new(Each::built(values))\n}}\n\n"
    ));
    code.push_str(&format!("pub const MODELS: &[crate::broker::models::ListedModel<dyn {its_trait}>] = &[\n"));
    for model in models {
        let its_struct = format!("{model}::{}", in_capitals_at_each_word(model));
        code.push_str(&format!(
            "    crate::broker::models::ListedModel {{\n        name: <{its_struct} as crate::broker::models::Model>::NAME,\n        settings: <{its_struct} as crate::broker::models::Model>::SETTINGS,\n        needs_ticks: <{its_struct} as crate::broker::models::Model>::NEEDS_TICKS,\n        built: boxed::<{its_struct}>,\n    }},\n"
        ));
    }
    code.push_str("];\n");
    code
}

fn main() {
    let models = Path::new(&env::var("CARGO_MANIFEST_DIR").unwrap()).join("..").join("..").join("development").join("dokimos").join("broker").join("models");
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    println!("cargo:rerun-if-changed={}", models.display());
    for entry in fs::read_dir(&models).unwrap() {
        let folder = entry.unwrap().path();
        if !folder.is_dir() {
            continue;
        }
        println!("cargo:rerun-if-changed={}", folder.display());
        let question = folder.file_name().unwrap().to_str().unwrap().to_string();
        let code = code_of(&question, &folder, &models_in(&folder));
        fs::write(out.join(format!("models_of_{question}.rs")), code).unwrap();
    }
}
