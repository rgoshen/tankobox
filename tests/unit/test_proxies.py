from starlette.requests import HTTPConnection

from tankobox.web.deps import Proxies


def connection(peer: str | None, **headers: str) -> HTTPConnection:
    return HTTPConnection(
        {
            "type": "http",
            "scheme": "http",
            "path": "/",
            "client": None if peer is None else (peer, 1),
            "headers": [
                (name.replace("_", "-").encode(), value.encode()) for name, value in headers.items()
            ],
        }
    )


def test_a_network_written_as_ipv6_matches_ipv4_peers() -> None:
    proxies = Proxies(["::ffff:10.0.0.0/104"])

    assert proxies.is_https(connection("10.1.2.3", x_forwarded_proto="https"))
    assert not proxies.is_https(connection("11.0.0.1", x_forwarded_proto="https"))


def test_any_hop_over_https_counts() -> None:
    proxies = Proxies(["10.0.0.1"])

    assert proxies.is_https(connection("10.0.0.1", x_forwarded_proto="HTTPS, http"))


def test_a_connection_without_a_peer_address_is_not_trusted() -> None:
    proxies = Proxies(["10.0.0.1"])

    assert proxies.client_address(connection(None, x_forwarded_for="198.51.100.1")) is None
