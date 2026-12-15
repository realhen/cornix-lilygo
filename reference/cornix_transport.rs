// Inserted only into a temporary copy of Trouble's host tests.
#[cfg(test)]
mod cornix_transport {
    use super::*;
    use crate::mock_controller::MockController;
    use crate::prelude::{BondInformation, ConnParams, ConnectionEvent, DefaultPacketPool, LongTermKey, SecurityLevel};
    use crate::{Address, HostResources};
    use bt_hci::event::EventPacket;
    use futures::FutureExt;

    #[test]
    fn both_directions_block_plaintext_and_smp_cannot_replace_the_bond() {
        let mut resources: HostResources<DefaultPacketPool, 2, 2> = HostResources::new();
        let stack = crate::new(MockController::new(), &mut resources).build();
        let peer = Address::random([1, 2, 3, 4, 5, 0xc6]);
        let bond = BondInformation::new(peer.into(), LongTermKey::new(1), SecurityLevel::EncryptedAuthenticated, true);
        stack.add_bond_information(bond.clone()).unwrap();
        stack.lock_provisioned_bonds();
        assert!(stack.add_bond_information(bond.clone()).is_err());
        assert!(stack.remove_bond_information(peer.into()).is_err());

        let ble = stack.host();
        let handle = ConnHandle::new(1);
        let mgr = ble.connections();
        mgr.connect(handle, peer, LeConnRole::Peripheral, ConnParams::new()).unwrap();
        let Poll::Ready(conn) = mgr.poll_accept(LeConnRole::Peripheral, &[], None) else { panic!() };
        let inject = |bytes: &[u8]| {
            ble.handle_acl(AclPacket::new(handle, AclPacketBoundary::FirstFlushable,
                AclBroadcastFlag::PointToPoint, bytes), &DummyHandler)
        };
        let write = &[4, 0, 4, 0, 0x12, 2, 0, 1];
        let notify = &[4, 0, 4, 0, 0x1b, 2, 0, 1];
        let smp = &[7, 0, 6, 0, 1, 3, 0, 9, 16, 0, 0];
        inject(write).unwrap();
        inject(notify).unwrap();
        inject(smp).unwrap();
        assert!(conn.next_gatt().now_or_never().is_none());
        assert!(conn.next_gatt_client().now_or_never().is_none());
        assert!(conn.next().now_or_never().is_none());

        mgr.handle_security_hci_event(EventPacket {
            kind: EventKind::EncryptionChangeV1, data: &[0, 1, 0, 1],
        }).unwrap();
        assert!(matches!(conn.next().now_or_never(), Some(ConnectionEvent::Encrypted {
            security_level: SecurityLevel::EncryptedAuthenticated, bond: Some(ref b),
        }) if *b == bond));
        assert!(conn.next_gatt().now_or_never().is_none());
        assert!(conn.next_gatt_client().now_or_never().is_none());
        inject(write).unwrap();
        inject(notify).unwrap();
        assert!(conn.next_gatt().now_or_never().is_some());
        assert!(matches!(conn.next_gatt_client().now_or_never(), Some(Some(_))));
        assert!(inject(smp).is_err());
        assert!(stack.with_bond_information(|b| b == [bond]));
    }
}
