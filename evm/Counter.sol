// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.30;

contract Counter {
    uint256 public count;

    function increment() external {
        if (count < 2) ++count;
    }

    function reset() external {
        count = 0;
    }
}
