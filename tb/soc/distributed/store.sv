`timescale 1ns/1ps
`default_nettype none
// Host writes the initial HBM contents through the controller. During loading
// ownership passes to the DMA, then to the local expert engine.
module store #(parameter int ID = 0) (
    input wire clk, rst_n, opened,
    input wire mem_w, mem_r,
    output wire mem_wr, mem_rr, mem_dv,
    input wire [14:0] mem_wa, mem_ra,
    input wire [2047:0] mem_wd,
    output wire [2047:0] mem_rd,
    input wire dma_w, dma_r,
    output wire dma_wr, dma_rr, dma_dv,
    input wire [24:0] dma_wa, dma_ra,
    input wire [2047:0] dma_wd,
    output wire [2047:0] dma_rd,
    output logic loaded
);
    logic host;
    logic [24:0] address;
    logic [2047:0] data;
    wire wr, rr, dv;
    wire [2047:0] rd;
    wire [31:0] writes, reads;
    hbm4_slice #(.A_W(20)) slice (
        .clk, .rst_n, .cfg_rate('0), .cfg_lat('0),
        .w_valid(loaded ? (opened ? mem_w : dma_w) : host), .w_ready(wr),
        .w_addr(loaded ? (opened ? 20'(mem_wa) : dma_wa[19:0]) : address[19:0]),
        .w_data(loaded ? (opened ? mem_wd : dma_wd) : data),
        .r_valid(loaded && (opened ? mem_r : dma_r)), .r_ready(rr),
        .r_addr(opened ? 20'(mem_ra) : dma_ra[19:0]),
        .d_valid(dv), .d_data(rd), .n_w(writes), .n_r(reads));
    assign {mem_wr, mem_rr, mem_dv} = opened ? {wr, rr, dv} : '0;
    assign {dma_wr, dma_rr, dma_dv} = loaded && !opened ? {wr, rr, dv} : '0;
    assign mem_rd = rd;
    assign dma_rd = rd;
    initial begin
        string path;
        int fd, n;
        {host, loaded} = '0;
        if (!$value$plusargs("work=%s", path)) $fatal;
        fd = $fopen($sformatf("%s/stack%0d.txt", path, ID), "r");
        if (!fd) $fatal;
        repeat (100) @(negedge clk);
        n = 0;
        while ($fscanf(fd, "%x %x", address, data) == 2) begin
            if (address >= 1<<20) $fatal(1, "preload address out of range");
            host = 1;
            do @(posedge clk); while (!wr);
            @(negedge clk);
            n++;
        end
        host = 0;
        if (!$feof(fd) || n == 0) $fatal(1, "malformed HBM image");
        $fclose(fd);
        repeat (512) @(negedge clk);
        loaded = 1;
        $display("STACK %d HBM words written %d at %t", ID, n, $time);
    end
    always @(posedge clk) if (loaded && !opened) begin
        if (dma_w || (dma_r && dma_ra >= 1<<20)) $fatal(1, "unexpected DMA address or direction");
    end
endmodule
`default_nettype wire
