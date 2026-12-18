use std::fs::File;
use std::path::Path;
use std::ptr::NonNull;
use std::sync::Arc;

use arrow::array::RecordBatch;
use arrow::buffer::Buffer;
use arrow::error::ArrowError;
use arrow::ipc::convert::try_fb_to_schema;
use arrow::ipc::reader::{FileDecoder, read_footer_length};
use arrow::ipc::{Block, root_as_footer};
use memmap2::Mmap;

// An Arrow file ends with the length of its footer, in four bytes, and the six letters ARROW1.
const BYTES_AFTER_THE_FOOTER: usize = 10;

fn bytes_of_a_block(whole: &Buffer, block: &Block) -> Result<Buffer, ArrowError> {
    let (first, length) = (block.offset() as usize, block.metaDataLength() as usize + block.bodyLength() as usize);
    if first + length > whole.len() {
        return Err(ArrowError::ParseError("a block of the file ends beyond the file's end".to_string()));
    }
    Ok(whole.slice_with_length(first, length))
}

// The rows of one Arrow file of a working copy, used where the file lies: each column points into the mapped file, and
// a file whose columns would have to be copied to be used is refused. The file stays mapped for as long as any column
// of it is held.
pub fn rows_of_a_mapped_file(path: &Path) -> Result<RecordBatch, ArrowError> {
    let file = File::open(path)?;
    // Safe as long as no program changes the file while it is mapped: a working copy's file is written whole, once,
    // before it is used.
    let mapped = unsafe { Mmap::map(&file)? };
    if mapped.len() < BYTES_AFTER_THE_FOOTER {
        return Err(ArrowError::ParseError("too short to be an Arrow file".to_string()));
    }
    let first_byte = match NonNull::new(mapped.as_ptr() as *mut u8) {
        Some(first_byte) => first_byte,
        None => return Err(ArrowError::ParseError("the file could not be mapped".to_string())),
    };
    let bytes = mapped.len();
    // Safe: the bytes belong to the map, and the buffer holds the map for as long as it lives.
    let whole = unsafe { Buffer::from_custom_allocation(first_byte, bytes, Arc::new(mapped)) };

    let footer_end = bytes - BYTES_AFTER_THE_FOOTER;
    let mut after_the_footer = [0u8; BYTES_AFTER_THE_FOOTER];
    after_the_footer.copy_from_slice(&whole[footer_end..]);
    let footer_length = read_footer_length(after_the_footer)?;
    if footer_length > footer_end {
        return Err(ArrowError::ParseError("the footer is longer than the file".to_string()));
    }
    let footer = match root_as_footer(&whole[footer_end - footer_length..footer_end]) {
        Ok(footer) => footer,
        Err(error) => return Err(ArrowError::ParseError(format!("the footer cannot be read: {error}"))),
    };
    let schema = match footer.schema() {
        Some(schema) => Arc::new(try_fb_to_schema(schema)?),
        None => return Err(ArrowError::ParseError("the footer names no columns".to_string())),
    };

    let mut decoder = FileDecoder::new(schema.clone(), footer.version()).with_require_alignment(true);
    if let Some(blocks_of_names) = footer.dictionaries() {
        for block in blocks_of_names {
            decoder.read_dictionary(block, &bytes_of_a_block(&whole, block)?)?;
        }
    }
    let blocks_of_rows = match footer.recordBatches() {
        Some(blocks_of_rows) => blocks_of_rows,
        None => return Ok(RecordBatch::new_empty(schema)),
    };
    match blocks_of_rows.len() {
        0 => Ok(RecordBatch::new_empty(schema)),
        1 => {
            let block = blocks_of_rows.get(0);
            match decoder.read_record_batch(block, &bytes_of_a_block(&whole, block)?)? {
                Some(rows) => Ok(rows),
                None => Ok(RecordBatch::new_empty(schema)),
            }
        }
        several => Err(ArrowError::ParseError(format!("{several} batches of rows, where a working copy's file holds one"))),
    }
}
