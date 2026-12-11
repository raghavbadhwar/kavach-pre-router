//! Experimental, standalone ASCII validation. No runtime integration.
//! Return 1 for valid, 0 for invalid, and -1 for non-ASCII (caller fallback).
use std::slice;

#[no_mangle]
pub unsafe extern "C" fn kavach_validate_ascii(data: *const u8, len: usize, pdf: bool) -> i32 {
    if data.is_null() { return -1; }
    let bytes = slice::from_raw_parts(data, len);
    if bytes.iter().any(|&b| b >= 128) { return -1; }
    let mut nonblank = false;
    for &b in bytes {
        if (b < 32 && b != b'\t' && b != b'\n' && b != b'\r' && !(pdf && b == 12)) || b == 127 {
            return 0;
        }
        if !matches!(b, b' ' | b'\t' | b'\n' | b'\r' | 12) { nonblank = true; }
    }
    if nonblank { 1 } else { 0 }
}
