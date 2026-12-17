//! Handler boundary. The built-in reference has a fixed membership and one transaction.
use super::{Node, Packet, Plan};

#[cfg(not(espnow))]
pub fn apply(mut node: Node, willing: bool, packet: Packet) -> (Node, Plan) {
    use Packet::*;
    let plan = match packet {
        Start if !node.started => {
            node.started = true;
            Plan::Prepare
        }
        Prepare(_) if node.decision.is_none() => {
            node.started = true;
            Plan::Vote(willing)
        }
        Vote(i, yes) if node.started && node.votes[i].is_none() && node.decision.is_none() => {
            node.votes[i] = Some(yes);
            if node.votes.contains(&None) {
                Plan::Idle
            } else {
                let yes = !node.votes.contains(&Some(false));
                node.decision = Some(yes);
                Plan::Decide(yes)
            }
        }
        Decision(_, yes) if node.started && node.decision.is_none() && (!yes || willing) => {
            node.decision = Some(yes);
            Plan::Report(yes)
        }
        _ => Plan::Idle,
    };
    (node, plan)
}

#[cfg(espnow)]
mod esp {
    include!(env!("TRANSITION_RS"));
}

#[cfg(espnow)]
impl From<esp::State> for Node {
    fn from(n: esp::State) -> Node {
        Node {
            started: n.started,
            votes: [n.p, n.q, n.r],
            decision: n.decision,
        }
    }
}

#[cfg(espnow)]
impl Default for Node {
    fn default() -> Self {
        esp::State::fresh().into()
    }
}

#[cfg(espnow)]
pub fn apply(node: Node, willing: bool, packet: Packet) -> (Node, Plan) {
    use esp::{on_frame, COORDINATOR as C, P, Q, R};
    let ids = [P, Q, R];
    let s = esp::State {
        started: node.started,
        p: node.votes[0],
        q: node.votes[1],
        r: node.votes[2],
        decision: node.decision,
    };
    let (n, output) = match packet {
        Packet::Start => esp::on_timer(C, s, esp::START),
        Packet::Prepare(i) => on_frame(ids[i], willing, s, C, &esp::prepare_frame()),
        Packet::Vote(i, yes) => on_frame(C, true, s, ids[i], &esp::vote_frame(yes)),
        Packet::Decision(i, yes) => on_frame(ids[i], willing, s, C, &esp::decision_frame(yes)),
    };
    let plan = match output {
        esp::Plan::Prepare => Plan::Prepare,
        esp::Plan::Vote(v) => Plan::Vote(v),
        esp::Plan::Decide(v) => Plan::Decide(v),
        esp::Plan::Report(v) => Plan::Report(v),
        esp::Plan::Idle => Plan::Idle,
    };
    (n.into(), plan)
}
