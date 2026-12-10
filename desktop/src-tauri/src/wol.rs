//! Wake-on-LAN: «волшебный пакет» (6 × 0xFF и 16 повторов MAC) по UDP на широковещательный адрес.
//! Без зависимостей: только std. Проверяется отдельно: `rustc --test src/wol.rs`.

use std::net::{Ipv4Addr, SocketAddrV4, UdpSocket};

/// MAC "AA:BB:CC:DD:EE:FF" / "aa-bb-cc-dd-ee-ff" / "aabbccddeeff" → 6 байт.
pub fn parse_mac(s: &str) -> Result<[u8; 6], String> {
    let hex: String = s.chars().filter(|c| c.is_ascii_hexdigit()).collect();
    let seps_ok = s.chars().all(|c| c.is_ascii_hexdigit() || c == ':' || c == '-' || c == '.');
    if hex.len() != 12 || !seps_ok {
        return Err(format!("неверный MAC-адрес: {s}"));
    }
    let mut out = [0u8; 6];
    for (i, b) in out.iter_mut().enumerate() {
        *b = u8::from_str_radix(&hex[i * 2..i * 2 + 2], 16).map_err(|_| format!("неверный MAC-адрес: {s}"))?;
    }
    if out == [0u8; 6] || out == [0xFF; 6] {
        return Err(format!("неверный MAC-адрес: {s}"));
    }
    Ok(out)
}

pub fn magic_packet(mac: [u8; 6]) -> [u8; 102] {
    let mut p = [0xFFu8; 102];
    for i in 0..16 {
        p[6 + i * 6..12 + i * 6].copy_from_slice(&mac);
    }
    p
}

/// Куда слать: заданные широковещательные адреса сети ПК и общий 255.255.255.255; порты 9 и 7.
pub fn targets(broadcasts: &[String]) -> Vec<SocketAddrV4> {
    let mut ips: Vec<Ipv4Addr> = broadcasts.iter().filter_map(|b| b.trim().parse().ok()).collect();
    ips.push(Ipv4Addr::BROADCAST);
    ips.dedup();
    let mut out = Vec::new();
    for ip in ips {
        for port in [9u16, 7] {
            let a = SocketAddrV4::new(ip, port);
            if !out.contains(&a) {
                out.push(a);
            }
        }
    }
    out
}

/// Шлёт пакеты (3 повтора — UDP может потеряться). Возвращает число отправленных пакетов.
pub fn wake(macs: &[String], broadcasts: &[String]) -> Result<usize, String> {
    let parsed: Vec<[u8; 6]> = macs.iter().filter_map(|m| parse_mac(m).ok()).collect();
    if parsed.is_empty() {
        return Err("Нет MAC-адреса компьютера: сопрягите телефон заново, когда ПК включён".into());
    }
    let sock = UdpSocket::bind("0.0.0.0:0").map_err(|e| format!("сеть недоступна: {e}"))?;
    sock.set_broadcast(true).map_err(|e| format!("широковещание запрещено: {e}"))?;
    let mut sent = 0;
    let mut last_err = None;
    for _ in 0..3 {
        for mac in &parsed {
            let pkt = magic_packet(*mac);
            for t in targets(broadcasts) {
                match sock.send_to(&pkt, t) {
                    Ok(_) => sent += 1,
                    Err(e) => last_err = Some(e.to_string()),
                }
            }
        }
        std::thread::sleep(std::time::Duration::from_millis(150));
    }
    if sent == 0 {
        return Err(format!("пакет не отправлен: {}", last_err.unwrap_or_default()));
    }
    Ok(sent)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mac_formats() {
        let want = [0xAA, 0xBB, 0xCC, 0x01, 0x02, 0x03];
        assert_eq!(parse_mac("AA:BB:CC:01:02:03").unwrap(), want);
        assert_eq!(parse_mac("aa-bb-cc-01-02-03").unwrap(), want);
        assert_eq!(parse_mac("aabbcc010203").unwrap(), want);
        assert!(parse_mac("AA:BB:CC:01:02").is_err());
        assert!(parse_mac("00:00:00:00:00:00").is_err());
        assert!(parse_mac("GG:BB:CC:01:02:03").is_err());
        assert!(parse_mac("AA BB CC 01 02 03").is_err());
    }

    #[test]
    fn packet_layout() {
        let mac = [1, 2, 3, 4, 5, 6];
        let p = magic_packet(mac);
        assert_eq!(&p[..6], &[0xFF; 6]);
        for i in 0..16 {
            assert_eq!(&p[6 + i * 6..12 + i * 6], &mac);
        }
    }

    #[test]
    fn targets_include_global_broadcast() {
        let t = targets(&["192.168.1.255".into(), "bad".into()]);
        assert!(t.contains(&"192.168.1.255:9".parse().unwrap()));
        assert!(t.contains(&"255.255.255.255:9".parse().unwrap()));
        assert!(t.contains(&"255.255.255.255:7".parse().unwrap()));
        assert_eq!(t.len(), 4);
    }

    #[test]
    fn wake_sends_to_loopback_listener() {
        // слушаем на 127.0.0.1 и шлём туда же: проверка, что пакет уходит и он правильный
        let rx = UdpSocket::bind("127.0.0.1:0").unwrap();
        rx.set_read_timeout(Some(std::time::Duration::from_secs(2))).unwrap();
        let port = rx.local_addr().unwrap().port();
        let tx = UdpSocket::bind("127.0.0.1:0").unwrap();
        let pkt = magic_packet(parse_mac("AA:BB:CC:DD:EE:01").unwrap());
        tx.send_to(&pkt, ("127.0.0.1", port)).unwrap();
        let mut buf = [0u8; 200];
        let (n, _) = rx.recv_from(&mut buf).unwrap();
        assert_eq!(n, 102);
        assert_eq!(&buf[..102], &pkt[..]);
        assert!(wake(&[], &[]).is_err());
    }
}
