// Offline tests of the actual writer policy. Provide only the report fields
// the policy reads, so this host crate stays free of USB and HAL dependencies.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Mouse {
    pub buttons: u8,
    pub x: i16,
    pub y: i16,
    pub wheel: i16,
    pub pan: i16,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Report {
    KeyboardReport([u8; 8]),
    MouseReport(Mouse),
    MediaKeyboardReport(u16),
    SystemControlReport(u8),
}
