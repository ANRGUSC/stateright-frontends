// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.30;

contract Contributions {
    uint256 public total;
    uint256 public immutable limit;
    mapping(address => uint256) public credit;
    event Added(address indexed contributor, string note, uint256 amount);

    constructor(uint256 cap) { limit = cap; }

    function add(string calldata note) external payable returns (uint256) {
        total += msg.value;
        credit[msg.sender] += msg.value;
        require(total <= limit, "full");
        emit Added(msg.sender, note, msg.value);
        return total;
    }
}
