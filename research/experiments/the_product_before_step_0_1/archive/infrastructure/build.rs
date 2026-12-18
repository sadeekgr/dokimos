// Finds the broker's ways, so that nothing lists them by hand. Each folder in development/dokimos/broker/ways/ is a
// concept, whose mod.rs states its trait, named after the folder in capitals at each word (fees holds Fees,
// fill_probability FillProbability). Each other .rs file in the folder is one way of it, named after the file, whose
// struct is the file's name written the same way (by_parts.rs holds ByParts). For each concept this writes ways_of_<concept>.rs in
// cargo's OUT_DIR, which the concept's mod.rs includes: it declares each way's module and lists every way with its name,
// its parameters, and how it is built as the concept's trait object, in the order the file names sort. A new way is a
// new file, and a way removed is its file removed.
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

// "by_parts" as a type's name: "ByParts".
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

// The ways of one concept: the name of every .rs file in its folder but mod.rs, sorted.
fn ways_in(folder: &Path) -> Vec<String> {
    let mut ways = Vec::new();
    for entry in fs::read_dir(folder).unwrap() {
        let path = entry.unwrap().path();
        if path.extension().and_then(std::ffi::OsStr::to_str) != Some("rs") {
            continue;
        }
        let name = path.file_stem().unwrap().to_str().unwrap().to_string();
        if name != "mod" {
            ways.push(name);
        }
    }
    ways.sort();
    ways
}

fn code_of(concept: &str, folder: &Path, ways: &[String]) -> String {
    let its_trait = in_capitals_at_each_word(concept);
    let mut code = format!("// Written by build.rs from the files in {}, one for each way of {concept}.\n\n", folder.display());
    for way in ways {
        let file = folder.join(format!("{way}.rs")).display().to_string();
        code.push_str(&format!("#[path = {file:?}]\npub mod {way};\n"));
    }
    code.push_str(&format!(
        "\nfn boxed<Each: crate::broker::ways::Way + {its_trait} + 'static>(values: &crate::broker::ways::Values) -> Box<dyn {its_trait}> {{\n    Box::new(Each::built(values))\n}}\n\n"
    ));
    code.push_str(&format!("pub const WAYS: &[crate::broker::ways::ListedWay<dyn {its_trait}>] = &[\n"));
    for way in ways {
        let its_struct = format!("{way}::{}", in_capitals_at_each_word(way));
        code.push_str(&format!(
            "    crate::broker::ways::ListedWay {{\n        name: <{its_struct} as crate::broker::ways::Way>::NAME,\n        parameters: <{its_struct} as crate::broker::ways::Way>::PARAMETERS,\n        needs_ticks: <{its_struct} as crate::broker::ways::Way>::NEEDS_TICKS,\n        built: boxed::<{its_struct}>,\n    }},\n"
        ));
    }
    code.push_str("];\n");
    code
}

fn main() {
    let ways = Path::new(&env::var("CARGO_MANIFEST_DIR").unwrap()).join("..").join("..").join("development").join("dokimos").join("broker").join("ways");
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    println!("cargo:rerun-if-changed={}", ways.display());
    for entry in fs::read_dir(&ways).unwrap() {
        let folder = entry.unwrap().path();
        if !folder.is_dir() {
            continue;
        }
        println!("cargo:rerun-if-changed={}", folder.display());
        let concept = folder.file_name().unwrap().to_str().unwrap().to_string();
        let code = code_of(&concept, &folder, &ways_in(&folder));
        fs::write(out.join(format!("ways_of_{concept}.rs")), code).unwrap();
    }
}
