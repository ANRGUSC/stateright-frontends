// Optional signature selections keep the bounded search on meaningful entry
// points. All argument vectors, labels, callers and reads come from the ABI.
const oz = "@openzeppelin/contracts/";
const v5 = "@openzeppelin/contracts-v5/";
const ens = "@ensdomains/ens-contracts/contracts/";
export const corpus = [
  [oz + "token/ERC20/ERC20"],
  [oz + "token/ERC721/ERC721"],
  [oz + "token/ERC1155/ERC1155"],
  [oz + "token/ERC20/presets/ERC20PresetFixedSupply"],
  [oz + "token/ERC20/presets/ERC20PresetMinterPauser"],
  [oz + "token/ERC721/presets/ERC721PresetMinterPauserAutoId"],
  [oz + "token/ERC1155/presets/ERC1155PresetMinterPauser"],
  [oz + "utils/escrow/Escrow"],
  [oz + "utils/escrow/RefundEscrow"],
  [oz + "finance/PaymentSplitter"],
  [v5 + "finance/VestingWallet"],
  [oz + "governance/TimelockController", ["schedule(address,uint256,bytes,bytes32,bytes32,uint256)"]],
  [v5 + "proxy/transparent/ProxyAdmin"],
  [v5 + "access/manager/AccessManager"],
  ["solady/src/tokens/WETH"],
  ["solady/src/utils/ERC1967Factory"],
  [ens + "root/Root"],
  [ens + "root/Controllable"],
  [ens + "root/Ownable"],
  [ens + "registry/ENSRegistry"],
  [ens + "resolvers/OwnedResolver"],
  [ens + "ethregistrar/BaseRegistrarImplementation"],
  [ens + "dnsregistrar/SimplePublicSuffixList"],
  [ens + "utils/UniversalResolver"],
  [ens + "utils/ERC20Recoverable"],
  ["solmate/src/tokens/WETH"],
  ["solmate/src/auth/authorities/RolesAuthority"],
  ["solmate/src/auth/authorities/MultiRolesAuthority"],
];
