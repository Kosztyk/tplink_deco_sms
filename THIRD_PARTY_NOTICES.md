# Third-party notices

The [project MIT license](LICENSE) covers the project's own code. Third-party components retain their respective licenses.

## Bundled code

[\_transport.py](custom_components/tplink_deco_sms/_transport.py) adapts the SSH and TMP transport from [mthsg/pydeco](https://github.com/mthsg/pydeco/blob/1e187b68befbc0dfc8f30b19fa5e229cc91388f9/src/pydeco/transport.py), copyright © 2026 mthsg. The integration adds host key verification, request restrictions, bounded reads and a single write per session.

The complete [MIT license and copyright notice](custom_components/tplink_deco_sms/LICENSE.pydeco) ships alongside the module. Keep that notice with redistributed copies or substantial portions of the transport. The [upstream license](https://github.com/mthsg/pydeco/blob/1e187b68befbc0dfc8f30b19fa5e229cc91388f9/LICENSE) corresponds to the revision cited in the module.

## Separately installed libraries

Home Assistant resolves the requirements in [manifest.json](custom_components/tplink_deco_sms/manifest.json). Neither library is bundled in the integration download.

| Dependency | Use | License |
| --- | --- | --- |
| [Paramiko 4.0.0](https://pypi.org/project/paramiko/4.0.0/) | SSH client | [LGPL-2.1](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html) |
| [tplink-deco-api 2.2.0](https://pypi.org/project/tplink-deco-api/2.2.0/) | Optional local web readings on Python 3.14 and newer | [MIT](https://github.com/roquerodrigo/tplink-deco-api/blob/54bcb588970e77bf2d8da6f0f142eb7158e09657/LICENSE), copyright © 2026 Rodrigo Roque |

If you distribute a package that includes these libraries, review the corresponding license, notice and source requirements for that package.

## Interoperability and trademarks

[Source and interoperability review](docs/PROVENANCE.md) documents the Android app mapping, the community protocol and feature references, and the limits of the review.

This is an unofficial Home Assistant integration for compatible TP-Link Deco devices. TP-Link and Deco are trademarks of their respective owners. Their names identify supported products. TP-Link has no affiliation with this project and does not sponsor or endorse it.
