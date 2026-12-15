use esp32_rmk_dongle_core::{ReceiverStatus, Side};

fn main() {
    let mut s = ReceiverStatus::default();
    s.usb_ready = true;
    s.layer = 1;
    s.set_link(Side::Left, true);
    s.set_link(Side::Right, true);
    s.set_battery(Side::Left, 75);
    s.set_battery(Side::Right, 92);
    for row in s.render_text() {
        println!("{}", std::str::from_utf8(&row).unwrap().trim_end());
    }
}
