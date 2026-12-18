use super::*;

fn ids_of(orders: &WaitingOrders<&'static str>) -> Vec<u64> {
    let mut ids = Vec::new();
    for (id, _) in orders.every() {
        ids.push(*id);
    }
    ids
}

// Order 7 takes longer to reach the broker than order 9.
#[test]
fn orders_wait_in_the_order_they_were_placed_whatever_order_they_reach_the_broker_in() {
    let mut orders = WaitingOrders::new();
    orders.add(3, "buy 10 units at the market").unwrap();
    orders.add(9, "buy 2 units with a stop at 105").unwrap();
    orders.add(7, "sell 5 units with a limit at 102").unwrap();
    assert_eq!(ids_of(&orders), vec![3, 7, 9]);
    assert_eq!(orders.order(7), Some(&"sell 5 units with a limit at 102"));
    assert_eq!(orders.order(4), None);
    assert_eq!(orders.add(7, "sell 5 units at the market"), Err("order 7 is already waiting".to_string()));
    assert_eq!(orders.order(7), Some(&"sell 5 units with a limit at 102"));
}

// Order 2 sells the 10 units order 1 bought; then the price falls to 94, and the stop-loss finds nothing to sell. Order
// 1 must not also end as having traded nothing.
#[test]
fn an_order_ends_once_and_a_second_ending_finds_nothing() {
    let mut orders = WaitingOrders::new();
    orders.add(1, "buy 10 units at the market, with a stop-loss at 95").unwrap();
    orders.add(2, "sell 10 units at the market").unwrap();
    orders.add(3, "buy 10 units with a limit at 90").unwrap();
    assert_eq!(orders.end(1), Ok("buy 10 units at the market, with a stop-loss at 95"));
    assert_eq!(orders.end(2), Ok("sell 10 units at the market"));
    assert_eq!(orders.end(1), Err("order 1 is not waiting: it has ended, or has not reached the broker".to_string()));
    assert_eq!(ids_of(&orders), vec![3]);
}

// Orders 2 and 3 fill; the limit at 95 is not reached, and is restated at 96 as it waits. Order 4 reaches the broker
// later. Gone through again, the list holds orders 1 and 4, and nothing of the two that ended.
#[test]
fn the_list_holds_only_the_orders_that_still_wait() {
    let mut orders = WaitingOrders::new();
    for (id, order) in [(1, "buy 5 units with a limit at 95"), (2, "sell 10 units at the market"), (3, "buy 5 units at the market")] {
        orders.add(id, order).unwrap();
    }
    assert_eq!(ids_of(&orders), vec![1, 2, 3]);
    orders.end(2).unwrap();
    orders.end(3).unwrap();
    assert!(orders.order(1).is_some() && orders.order(2).is_none() && orders.order_mut(3).is_none());
    *orders.order_mut(1).unwrap() = "buy 5 units with a limit at 96";
    orders.add(4, "buy 5 units at the market").unwrap();
    let mut gone_through = Vec::new();
    for (id, order) in orders.every() {
        gone_through.push((*id, *order));
    }
    assert_eq!(gone_through, vec![(1, "buy 5 units with a limit at 96"), (4, "buy 5 units at the market")]);
}
