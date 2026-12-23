// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.30;

// Local verification fixtures. Recipients in these scenarios are EOAs.
contract DeliveryEscrow {
    address payable immutable buyer;
    address payable immutable seller;
    uint256 immutable expires;
    enum Phase { Funded, Shipped, Released, Refunded }
    Phase public phase;

    constructor(address payable vendor) payable {
        require(msg.value > 0 && vendor != msg.sender);
        buyer = payable(msg.sender);
        seller = vendor;
        expires = block.timestamp + 36;
    }

    function ship() external {
        require(msg.sender == seller && phase == Phase.Funded && block.timestamp < expires);
        phase = Phase.Shipped;
    }

    function accept() external {
        require(msg.sender == buyer && phase == Phase.Shipped);
        phase = Phase.Released;
        seller.transfer(address(this).balance);
    }

    function refund() external {
        require(msg.sender == buyer && phase == Phase.Funded && block.timestamp >= expires);
        phase = Phase.Refunded;
        buyer.transfer(address(this).balance);
    }
}

contract StoreCredit {
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;
    event Transfer(address indexed from, address indexed to, uint256 amount);

    constructor(uint256 supply) {
        balanceOf[msg.sender] = supply;
    }

    function approve(address spender, uint256 amount) external {
        allowance[msg.sender][spender] = amount;
    }

    function transferFrom(address owner, address recipient, uint256 amount) external {
        allowance[owner][msg.sender] -= amount;
        move(owner, recipient, amount);
    }

    function transfer(address recipient, uint256 amount) external {
        move(msg.sender, recipient, amount);
    }

    function move(address owner, address recipient, uint256 amount) private {
        require(recipient != address(0));
        balanceOf[owner] -= amount;
        balanceOf[recipient] += amount;
        emit Transfer(owner, recipient, amount);
    }
}

contract TimedAuction {
    address payable immutable seller;
    uint256 immutable deadline;
    address public leader;
    uint256 public price;
    bool public settled;
    mapping(address => uint256) public refunds;

    constructor() {
        seller = payable(msg.sender);
        deadline = block.timestamp + 36;
    }

    function bid() external payable {
        require(block.timestamp < deadline && msg.value > price);
        refunds[leader] += price;
        leader = msg.sender;
        price = msg.value;
    }

    function withdraw() external {
        uint256 amount = refunds[msg.sender];
        require(amount > 0);
        refunds[msg.sender] = 0;
        payable(msg.sender).transfer(amount);
    }

    function settle() external {
        require(block.timestamp >= deadline && !settled);
        settled = true;
        seller.transfer(price);
    }
}

contract JointPayout {
    mapping(address => bool) public signer;
    mapping(address => bool) public approved;
    uint256 public count;
    bool public paid;
    address payable immutable beneficiary;

    constructor(address second, address third, address payable recipient) payable {
        require(msg.sender != second && second != third && msg.sender != third);
        signer[msg.sender] = signer[second] = signer[third] = true;
        beneficiary = recipient;
    }

    function approve() external {
        require(!paid && signer[msg.sender] && !approved[msg.sender]);
        approved[msg.sender] = true;
        count++;
    }

    function execute() external {
        require(!paid && count >= 2);
        paid = true;
        beneficiary.transfer(address(this).balance);
    }
}
