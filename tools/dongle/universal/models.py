"""Model metadata for the encrypted, single-keyboard split protocol."""
from pathlib import Path

from boards import BOARDS
from generate import replace, require

# Wire IDs are permanent. Never derive them from profile order or reuse a retired ID.
MODEL_IDS = {
    "cornix": 1, "corne": 2, "corne-5": 3, "lily58": 4, "sofle": 5,
    "iris": 6, "kyria": 7, "aurora-corne": 8, "aurora-lily58": 9,
    "jorne": 10, "helix": 11, "lotus58": 12, "sweep": 13,
}


def title_source():
    labels = {"cornix": "CORNIX LP", **{name: board.label for name, board in BOARDS.items()}}
    require(labels.keys() == MODEL_IDS.keys(), "Assign a permanent model ID to every profile")
    require(len(set(MODEL_IDS.values())) == len(labels), "Duplicate model ID")
    cases = []
    for model, label in labels.items():
        code = MODEL_IDS[model]
        require(0 < code < 256 and 0 < len(label) <= 9 and label.isascii()
                and all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 " for c in label),
                "Invalid display model")
        cases.append(f'        {code} => *b"{label:<9}",')
    return Path(__file__).with_name("model.rs.in").read_text().replace("@LABELS@", "\n".join(cases))


def add_message(rmk):
    # Append the variant so all existing event discriminants remain stable.
    replace(rmk/'split/mod.rs', '    SystemReset,\n}', '''    SystemReset,
    ModelBattery(BatteryStatusEvent, u8),
}''')


def patch_half(rmk, model):
    add_message(rmk)
    sender = rmk/'split/peripheral.rs'
    # Both the initial cached response (including unknown charge) and later updates.
    code = MODEL_IDS[model]
    replace(sender, 'SplitMessage::BatteryStatus(e),', f'SplitMessage::ModelBattery(e, {code}),')
    replace(sender, '''.write(&SplitMessage::BatteryStatus(
                                    crate::input_device::battery::current_battery_status().into(),
                                ))''', f'''.write(&SplitMessage::ModelBattery(
                                    crate::input_device::battery::current_battery_status().into(),
                                    {code},
                                ))''')


def patch_receiver(tree, rmk, screen):
    add_message(rmk)
    split = rmk/'split'
    (split/'model.rs').write_text(title_source())
    replace(split/'mod.rs', 'pub mod central;', 'pub mod central;\npub mod model;')
    # The BLE reader checks the encrypted, bonded connection before handing us a message.
    marker = 'SplitMessage::BatteryStatus(state) => crate::state::set_peripheral_battery(self.id, state.0),'
    replace(split/'driver.rs', marker, marker + '''
            SplitMessage::ModelBattery(state, model) => {
                super::model::MODELS.report(self.id, model);
                crate::state::set_peripheral_battery(self.id, state.0);
            }''')
    central = split/'ble/central.rs'
    replace(central, '                    bench::stop(id, reason);',
            '''                    bench::stop(id, reason);
                    crate::split::model::MODELS.clear(id);''')
    replace(screen, '        if self.status.pairing_seconds == 0\n            && self.pair_button.',
            '''        rmk::split::model::MODELS.render(&mut lines[0], ready);
        if self.status.pairing_seconds == 0
            && self.pair_button.''')

    # The original pixel fixture depicts a Cornix. Render it through the model selector.
    test = tree/'tests/lilygo_frame.rs'
    replace(test, '    let lines = status.render_text();', '''    let mut lines = status.render_text();
    let models = model::Models::new();
    models.report(0, 1);
    models.render(&mut lines[0], 1);''')
    test.write_text('#[path = "../.upstream/rmk/rmk/src/split/model.rs"]\npub mod model;\n' + test.read_text()
                    + Path(__file__).with_name('title_test.rs.in').read_text())
