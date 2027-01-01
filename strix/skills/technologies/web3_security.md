---
name: web3_security
description: "Web3, dApp, and EVM/Solidity smart contract security testing: SIWE wallet auth, RPC/relayer exposure, reentrancy, access control, proxy init, oracle/flash-loan manipulation, and signature replay."
---

# Web3, dApp & Smart Contract Security Testing

Cover both **on-chain smart contracts (Solidity / EVM)** and **off-chain dApp backends/frontends** (SIWE wallet auth, JSON-RPC nodes, relayers, indexers, and signing flows).

## 1. Safety & Scope Rules

- **Read-only first:** Use source analysis (`rg`, `ast-grep`, `slither`/`forge` if available) and read-only `eth_call` / `cast call` or local `anvil` forks.
- **Confirmation rule:** Never sign or broadcast state-changing transactions to live mainnets/testnets without explicit user confirmation (`wait_for_user`).

## 2. Off-Chain dApp, Wallet Auth (SIWE) & RPC Testing

Test the Web2-to-Web3 bridge with `repeat_request`, `identity_diff`, and `replay_tamper_suite`:
- **Sign-In With Ethereum (SIWE) / Wallet Login:**
  - Verify the backend checks **all** EIP-4361 fields: `domain`, `uri`, `chainId`, `nonce` (single-use, bound to session), `expirationTime`, and `notBefore`.
  - Test **signature replay** (reusing the same signed message/nonce after logout or across sessions), **address spoofing** (changing `address` in the JSON body while keeping `user_a`'s signature), and **cross-domain/cross-chain replay**.
  - Check **account linking / IDOR** via `identity_diff` after authenticating with two wallets (`save_auth_session` for `wallet_a`, `wallet_b`).
- **JSON-RPC & Node Exposure:**
  - Check if internal/public RPC endpoints expose privileged namespaces (`admin_*`, `debug_*`, `miner_*`, `personal_*`, `txpool_*`, `eth_accounts`, `eth_sign`).
- **Meta-Transactions & Relayers (ERC-2771):**
  - Check if a trusted forwarder can be spoofed, if `_msgSender()` appends arbitrary 20-byte addresses directly on a non-forwarder call, or if a gas-sponsoring relayer lacks target/selector allowlists.
- **Frontend Signing & Permit:**
  - Inspect ABI/JS bundles for blind-signing `eth_sign`, missing `spender`/`deadline` bounds, or `ERC20Permit` frontrunning DoS.

## 3. On-Chain Smart Contract Audit Checklist (Solidity / EVM)

### A. Access Control & Upgradeable Proxies
- `tx.origin` used for authorization instead of `msg.sender` (phishing via intermediary contract).
- Unprotected `initialize()` / `init()` on implementation contracts or UUPS/Transparent proxies (`_disableInitializers()` missing in constructor).
- `delegatecall` to user-controlled addresses or storage-layout collisions between proxy and implementation.
- Missing role/ownership checks on `mint`, `burn`, `pause`, `upgradeTo`, `withdraw`, or `setFee`.

### B. Reentrancy & Callback Hooks
- External calls (`.call{value: ...}`, `safeTransferFrom`, ERC721/ERC1155 `onERC721Received`/`onERC1155Received`, ERC777 `tokensReceived`, flash-loan callbacks) executed **before** state updates (Checks-Effects-Interactions violation).
- **Read-only reentrancy:** `view` functions (such as `get_virtual_price()` or share-price getters) read by an external protocol mid-withdrawal while state is inconsistent.

### C. Oracles, Flash Loans & Accounting
- Spot-price reads from AMM reserves (`getReserves()`, `slot0()`) instead of manipulation-resistant TWAP or decentralized oracles.
- Chainlink `latestRoundData()` missing checks for `price > 0`, `updatedAt` staleness threshold, `answeredInRound >= roundId`, or L2 sequencer uptime feed.
- **Vault / ERC4626 inflation:** First-depositor share-price manipulation via direct token donation.
- **Precision & Token Quirks:** Division before multiplication, rounding in user's favor on deposit/withdraw, fee-on-transfer / rebasing tokens, or non-standard ERC20s without `bool` return (`SafeERC20` missing).

### D. Signatures & Replay
- `ecrecover` returning `address(0)` accepted when `v`/`r`/`s` are invalid (if `owner == address(0)` or uninitialized).
- Signature malleability (`s` not restricted to lower half of secp256k1 curve; OpenZeppelin `ECDSA` not used).
- Missing `nonce`, `block.chainid`, `address(this)`, or `deadline` in signed payloads / EIP-712 domain separator.

### E. MEV & Slippage
- Swaps/liquidations with `amountOutMin = 0` or `deadline = block.timestamp` (sandwichable).

## 4. Verification

- With Foundry (`forge` / `anvil`) available, write a minimal Foundry test against a pinned local fork demonstrating the exact state corruption, unauthorized mint/drain, or broken invariant.
- For dApp API/SIWE flaws, provide reproducible `curl` / `repeat_request` / `identity_diff` evidence showing unauthorized wallet impersonation or privilege escalation.
